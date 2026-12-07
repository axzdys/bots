"""tg-omni-collector：链接 / 文章 / 转发内容 / 文件备注收集器。

自动提取标题、摘要与标签，写入共享资源库（SQLite + FTS5）。
"""
import re
from core.bus import Outbound
from core.utils import extract_keywords, truncate
from .tg_base import TgBot

DOMAIN_TAGS = [
    (re.compile(r"github\.com", re.I), "代码"),
    (re.compile(r"arxiv\.org", re.I), "论文"),
    (re.compile(r"youtube\.com|bilibili\.com|youtu\.be", re.I), "视频"),
    (re.compile(r"zhuanlan\.zhihu\.com|juejin\.cn|jianshu\.com|sspai\.com|medium\.com", re.I), "文章"),
    (re.compile(r"docs?\.|confluence|notion\.so|yuque", re.I), "文档"),
    (re.compile(r"cloudflare|aliyun|tencent|aws|azure", re.I), "云服务"),
]

CATEGORY_HINTS = {
    "运维": ["服务器", "部署", "nginx", "docker", "k8s", "监控", "巡检", "域名", "证书"],
    "开发": ["代码", "python", "sql", "api", "框架", "数据库", "算法"],
    "设计": ["设计", "ui", "配色", "字体", "海报"],
    "生活": ["食谱", "旅游", "电影", "购物", "健身"],
}


def kind_of(text: str, attachments: list) -> str:
    if attachments:
        return "file"
    if re.search(r"https?://", text or ""):
        return "url"
    return "note"


def guess_domain_tag(url: str) -> str | None:
    for pat, tag in DOMAIN_TAGS:
        if pat.search(url):
            return tag
    return None


def title_from_url(url: str) -> str:
    m = re.search(r"https?://([^/]+)(/[^?#]*)?", url)
    host = m.group(1) if m else url
    path = (m.group(2) or "").rstrip("/").split("/")
    slug = path[-1] if path and path[-1] else ""
    slug = re.sub(r"\.\w+$", "", slug)
    slug = re.sub(r"[-_+]", " ", slug).strip()
    return f"{slug or host}（{host}）"


def summarize(body: str, limit: int = 90) -> str:
    body = re.sub(r"\s+", " ", (body or "").strip())
    return truncate(body, limit)


def auto_tags(kind: str, url: str, body: str) -> list[str]:
    tags: list[str] = []
    if kind == "url":
        dt = guess_domain_tag(url)
        if dt:
            tags.append(dt)
    text_for_tags = f"{url} {body}"
    for cat, hints in CATEGORY_HINTS.items():
        if any(h in text_for_tags.lower() for h in hints):
            tags.append(cat)
    tags += [t for t in extract_keywords(body or title_from_url(url), topn=4) if len(t) >= 2]
    seen, out = set(), []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out[:6]


class TgOmniCollector(TgBot):
    bot_id = "tg-omni-collector"
    name = "全能资源收集器"
    description = "链接/文章/转发/文件备注自动提取入库"
    help_text = (
        "📥 资源收集器：直接发送链接、文章正文或转发内容即可收藏。\n"
        "· 收藏 <url> [备注]\n· 备注 <标题>\\n<正文>\n· /list [N] 最近收藏\n· /stats 收藏统计"
    )
    commands = [
        ("list", "查看最近收藏"),
        ("stats", "收藏统计"),
        ("collect", "收藏一个链接或笔记"),
    ]

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/list")
        if arg is not None or text.startswith("最近收藏"):
            return [self._list_reply()]
        arg = self.cmd_arg(text, "/stats")
        if arg is not None or text.startswith("收藏统计"):
            return [self._stats_reply()]
        arg = self.cmd_arg(text, "/collect")
        if arg is not None:
            return [self._collect(arg, msg)]
        if text.startswith("收藏"):
            return [self._collect(text[2:].strip(), msg)]
        if msg.attachments:
            return [self._collect_file(msg)]
        # 无指令前缀：含 URL 或多行正文 => 自动收集
        if kind_of(text, msg.attachments) in ("url",) or len(text.splitlines()) >= 2:
            return [self._collect(text, msg)]
        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("发送链接、文章正文或多行备注即可收藏；「帮助」查看指令。")]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("🕘 最近收藏", {"action": "list"})
        kb.row("📊 收藏统计", {"action": "stats"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _list_reply(self):
        """最近收藏：每条挂「看详情」按钮。"""
        rows = self.db.find_records(bot=self.bot_id, type="resource", limit=8)
        if not rows:
            kb = self.kb()
            kb.row("📊 收藏统计", {"action": "stats"})
            return self.reply_kb("暂无收藏。", kb)
        lines = ["🕘 最近收藏："]
        kb = self.kb()
        for r in rows:
            d = r["data"]
            url_part = f"  ↳ {d['url']}" if d.get("url") else ""
            lines.append(f"  #{r['id']} [{d.get('kind')}] 《{d.get('title')}》 "
                         f"{' '.join('#' + t for t in d.get('tags', []))}{url_part}")
            kb.row(f"🔎 详情 #{r['id']}", {"action": "detail", "id": str(r["id"])})
        kb.row("📊 收藏统计", {"action": "stats"})
        return self.reply_kb("\n".join(lines), kb)

    def _stats_reply(self):
        kb = self.kb()
        kb.row("🕘 最近收藏", {"action": "list"})
        return self.reply_kb(self._stats(), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "list":
            return [self._list_reply()]
        if action == "stats":
            return [self._stats_reply()]
        if action == "detail":
            rid = args[0] if args else ""
            row = self.db.get_record(int(rid)) if rid.isdigit() else None
            if not row:
                return [self.reply_text("记录不存在。")]
            d = row["data"]
            kb = self.kb()
            if d.get("url"):
                kb.row("🔗 打开链接", {"action": "noop"}, url=d["url"])
            kb.row("🕘 最近收藏", {"action": "list"})
            return self.reply_kb(
                f"📄 《{d.get('title')}》\n\n{d.get('summary') or '(无摘要)'}\n\n"
                f"标签：{' '.join('#' + t for t in d.get('tags', [])) or '-'}\n链接：{d.get('url') or '-'}",
                kb,
            )
        return [self.reply_text("未知操作。")]

    # ------------------------------------------------------------ 收集
    def _collect(self, text: str, msg) -> Outbound:
        url = ""
        m = re.search(r"https?://\S+", text)
        if m:
            url = m.group(0).rstrip("，。；！？)】]")
        body = text.replace(url, "").strip() if url else text
        lines = [ln for ln in body.splitlines() if ln.strip()]
        kind = kind_of(text, msg.attachments)
        title = (lines[0][:60].strip() if lines else "") or (title_from_url(url) if url else "无标题笔记")
        summary = summarize(" ".join(lines[1:]) or body or title)
        tags = auto_tags(kind, url or "", body or title)
        rid = self.db.add_record(
            self.bot_id, "resource",
            {"title": title, "summary": summary, "tags": tags, "url": url, "kind": kind,
             "collected_by": msg.user_name},
        )
        tag_str = " ".join(f"#{t}" for t in tags) or "#未分类"
        kb = self.kb()
        kb.row(f"🔎 详情 #{rid}", {"action": "detail", "id": str(rid)}, style="primary")
        kb.row("🕘 最近收藏", {"action": "list"})
        return self.reply_kb(
            f"✅ 已收藏 #{rid}《{title}》\n摘要：{summary or '-'}\n标签：{tag_str}\n类型：{kind}",
            kb,
        )

    def _collect_file(self, msg) -> Outbound:
        att = msg.attachments[0]
        name = att.get("name") or "未命名文件"
        note = (msg.text or "").strip() or "（无备注）"
        tags = auto_tags("file", name, note)
        rid = self.db.add_record(
            self.bot_id, "resource",
            {"title": f"文件：{name}", "summary": summarize(note), "tags": tags,
             "url": att.get("path", ""), "kind": "file", "collected_by": msg.user_name},
        )
        kb = self.kb()
        kb.row(f"🔎 详情 #{rid}", {"action": "detail", "id": str(rid)}, style="primary")
        kb.row("🕘 最近收藏", {"action": "list"})
        return self.reply_kb(
            f"📎 文件已收藏 #{rid}《文件：{name}》\n备注：{note}\n标签：{' '.join('#' + t for t in tags)}",
            kb,
        )

    # ------------------------------------------------------------ 查询
    def _list_recent(self, limit: int = 8) -> str:
        rows = self.db.find_records(bot=self.bot_id, type="resource", limit=limit)
        if not rows:
            return "暂无收藏。"
        lines = ["🕘 最近收藏："]
        for r in rows:
            d = r["data"]
            url_part = f"  ↳ {d['url']}" if d.get("url") else ""
            lines.append(f"  #{r['id']} [{d.get('kind')}] 《{d.get('title')}》 {' '.join('#' + t for t in d.get('tags', []))}{url_part}")
        return "\n".join(lines)

    def _stats(self) -> str:
        rows = self.db.find_records(bot=self.bot_id, type="resource", limit=1000)
        by_kind: dict = {}
        tag_count: dict = {}
        for r in rows:
            k = r["data"].get("kind", "note")
            by_kind[k] = by_kind.get(k, 0) + 1
            for t in r["data"].get("tags", []):
                tag_count[t] = tag_count.get(t, 0) + 1
        top_tags = sorted(tag_count.items(), key=lambda x: -x[1])[:8]
        return (
            f"📊 收藏统计：共 {len(rows)} 条\n"
            f"  类型：{' '.join(f'{k}×{v}' for k, v in sorted(by_kind.items(), key=lambda x: -x[1]))}\n"
            f"  高频标签：{' '.join(f'#{t}×{c}' for t, c in top_tags) or '-'}"
        )
