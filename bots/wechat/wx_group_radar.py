"""wx-group-radar：批量群聊记录过滤水贴，提炼话题/结论/链接/待回复。"""
import re
from collections import Counter

from core.utils import extract_keywords, is_water_post, truncate
from .wx_base import WxBot

LINE_RE = re.compile(r"^([^:：]{1,20})[:：]\s*(.*)$")
URL_RE = re.compile(r"https?://\S+")
QUESTION_RE = re.compile(r"(\?|？|吗[?？]?|怎么|如何|为什么|啥时候|什么时候|哪位|求| HELP |help)", re.I)


def parse_chat_lines(text: str) -> list[dict]:
    """解析「发送者: 内容」行，无法解析的行并入上一条消息。"""
    msgs = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = LINE_RE.match(line)
        if m and m.group(2).strip():
            msgs.append({"sender": m.group(1).strip(), "text": m.group(2).strip()})
        elif msgs:
            msgs[-1]["text"] += "\n" + line
    return msgs


def build_digest(msgs: list[dict], title: str = "群聊摘要") -> dict:
    """过滤水贴并聚类话题，返回摘要结构。"""
    valid = [m for m in msgs if not is_water_post(m["text"])]
    water_count = len(msgs) - len(valid)

    # 话题聚类：按共享关键词贪心合并
    topics: list[dict] = []
    for m in valid:
        kws = set(extract_keywords(m["text"], topn=5))
        best, best_overlap = None, 0
        for t in topics:
            overlap = len(kws & t["kw_set"])
            if overlap > best_overlap:
                best, best_overlap = t, overlap
        if best is not None and best_overlap >= 1:
            best["kw_set"] |= kws
            best["msgs"].append(m)
            best["kw_counter"].update(kws)
        else:
            topics.append({"kw_set": set(kws), "msgs": [m], "kw_counter": Counter(kws)})

    topic_views = []
    for t in sorted(topics, key=lambda x: -len(x["msgs"])):
        if len(t["msgs"]) == 0:
            continue
        top_kw = t["kw_counter"].most_common(1)[0][0] if t["kw_counter"] else "杂项"
        topic_views.append({
            "title": top_kw,
            "count": len(t["msgs"]),
            "participants": sorted({m["sender"] for m in t["msgs"]}),
            "samples": [truncate(m["text"], 46) for m in t["msgs"][:2]],
        })
    topic_views = topic_views[:6]

    links = []
    for m in valid:
        for url in URL_RE.findall(m["text"]):
            links.append({"sender": m["sender"], "url": url.rstrip("，。；"), })
    todo_reply = []
    for m in valid:
        if QUESTION_RE.search(m["text"]):
            todo_reply.append({"sender": m["sender"], "text": truncate(m["text"], 50)})

    conclusions = []
    for m in valid:
        if re.search(r"(结论|决定|定下来|最终|拍板|敲定|所以|综上)", m["text"]):
            conclusions.append({"sender": m["sender"], "text": truncate(m["text"], 60)})

    return {
        "title": title,
        "total": len(msgs),
        "valid": len(valid),
        "water": water_count,
        "topics": topic_views,
        "links": links[:10],
        "conclusions": conclusions[:5],
        "todo_reply": todo_reply[:8],
        "participants": sorted({m["sender"] for m in valid}),
    }


def render_digest(d: dict) -> str:
    lines = [f"📡 {d['title']}（{d['total']} 条消息，过滤水贴 {d['water']} 条，有效 {d['valid']} 条）"]
    if d["topics"]:
        lines.append("—— 核心话题 ——")
        for i, t in enumerate(d["topics"], 1):
            lines.append(f"{i}. 【{t['title']}】{t['count']} 条 ｜ 参与：{'、'.join(t['participants'][:5])}")
            for s in t["samples"]:
                lines.append(f"    · {s}")
    if d["conclusions"]:
        lines.append("—— 关键结论 ——")
        for c in d["conclusions"]:
            lines.append(f"  ✅ [{c['sender']}] {c['text']}")
    if d["links"]:
        lines.append("—— 共享链接 ——")
        for l in d["links"]:
            lines.append(f"  🔗 [{l['sender']}] {l['url']}")
    if d["todo_reply"]:
        lines.append("—— 待回复 ——")
        for t in d["todo_reply"]:
            lines.append(f"  ❓ [{t['sender']}] {t['text']}")
    lines.append(f"参与成员：{'、'.join(d['participants'][:12])}")
    return "\n".join(lines)


class WxGroupRadar(WxBot):
    bot_id = "wx-group-radar"
    name = "群聊摘要雷达"
    description = "批量群聊记录 → 过滤水贴 → 话题/结论/链接/待回复"
    help_text = (
        "📡 群聊雷达：直接粘贴批量群聊记录（格式「张三: 消息」），自动生成摘要。\n"
        "· 摘要历史          查看历史摘要\n"
        "· 摘要 <关键词>     检索历史摘要"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("摘要历史"):
            return [self.reply_text(self._history())]
        if text.startswith("摘要 "):
            return [self.reply_text(self._search(text[3:].strip()))]
        msgs = parse_chat_lines(text)
        if len(msgs) < 2:
            return [self.reply_text("请粘贴批量群聊记录（每行「发送者: 内容」），至少 2 条。")]
        digest = build_digest(msgs, title=f"群聊摘要 #{msg.chat_id}")
        rendered = render_digest(digest)
        self.db.add_record(self.bot_id, "digest", digest, raw_text=rendered)
        return [self.reply_text(rendered)]

    def _history(self) -> str:
        rows = self.db.find_records(self.bot_id, "digest", limit=10)
        if not rows:
            return "暂无历史摘要。"
        lines = ["🗂️ 历史摘要："]
        for r in rows:
            lines.append(f"  #{r['id']} {r['data']['title']}（有效 {r['data']['valid']} 条，话题 {len(r['data']['topics'])} 个）")
        return "\n".join(lines)

    def _search(self, kw: str) -> str:
        rows = self.db.search_records(self.bot_id, kw, limit=5)
        if not rows:
            return f"历史摘要中未找到「{kw}」。"
        lines = [f"🔍 在 {len(rows)} 条历史摘要中命中："]
        for r in rows:
            lines.append(f"  #{r['id']} {r['highlight']}")
        return "\n".join(lines)
