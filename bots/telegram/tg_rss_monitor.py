"""tg-rss-monitor：RSS/信息源订阅 + 关键词过滤 + 定时抓取去重推送。

沙盒内建 Mock 抓取通道：register_mock_feed(url, xml) 注入样本，
未注入且无网络时抓取返回提示，保证离线可完整测试订阅/去重/过滤/推送流转。
"""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from urllib import request as urlrequest
from urllib.error import URLError

from core.bus import Outbound
from core.config import env_int
from core.utils import now_iso, truncate
from .tg_base import TgBot


def parse_feed(xml_text: str) -> list[dict]:
    """解析 RSS 2.0 与 Atom，返回 [{id,title,link,summary,published_ts}]。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as e:
        raise ValueError(f"XML 解析失败: {e}") from e

    def _txt(el, tag):
        node = el.find(tag)
        return (node.text or "").strip() if node is not None else ""

    def _to_ts(s: str) -> int:
        if not s:
            return 0
        try:
            return int(parsedate_to_datetime(s).timestamp())
        except (TypeError, ValueError):
            try:
                from datetime import datetime

                return int(datetime.fromisoformat(s[:19]).timestamp())
            except ValueError:
                return 0

    items = []
    rss = root.find("channel") if root.tag == "rss" else (root if root.tag.endswith("feed") else None)
    if rss is None and root.tag == "rdf:RDF":
        rss = root
    if rss is not None:
        for item in rss.iter("item"):
            items.append({
                "id": _txt(item, "guid") or _txt(item, "link"),
                "title": _txt(item, "title"),
                "link": _txt(item, "link"),
                "summary": re.sub(r"<[^>]+>", "", _txt(item, "description")),
                "published_ts": _to_ts(_txt(item, "pubDate")),
            })
        for entry in rss.iter("entry"):
            link_el = entry.find("link")
            link = link_el.get("href") if link_el is not None else ""
            updated = _txt(entry, "updated") or _txt(entry, "published")
            items.append({
                "id": _txt(entry, "id") or link,
                "title": _txt(entry, "title"),
                "link": link,
                "summary": re.sub(r"<[^>]+>", "", _txt(entry, "summary") or _txt(entry, "content")),
                "published_ts": _to_ts(updated),
            })
    return items


class TgRssMonitor(TgBot):
    bot_id = "tg-rss-monitor"
    name = "RSS 订阅监控"
    description = "订阅信息源 + 关键词过滤 + 抓取去重推送"
    help_text = (
        "📡 RSS 监控指令：\n"
        "· 订阅 <url|名称> [关键词1,关键词2]   添加订阅\n"
        "· 退订 <编号|url>      取消订阅\n"
        "· 订阅列表            查看订阅源\n"
        "· 抓取                立即抓取全部订阅（去重 + 高优推送）"
    )
    commands = [
        ("subscribe", "订阅一个信息源"),
        ("unsubscribe", "取消订阅"),
        ("feeds", "查看订阅列表"),
        ("fetch", "立即抓取全部订阅"),
        ("help", "查看指令说明"),
    ]

    def __init__(self, db, bus=None, cfg: dict | None = None):
        super().__init__(db, bus, cfg)
        self.mock_feeds: dict[str, str] = {}
        self.fetch_interval_min = int(self.cfg.get("fetch_interval_min", env_int("RSS_FETCH_INTERVAL_MIN", 30)))
        self._fetch_count = 0

    def register_mock_feed(self, url: str, xml_text: str) -> None:
        self.mock_feeds[url] = xml_text

    # ------------------------------------------------------------ 指令
    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/subscribe")
        if arg is not None:
            return [self._subscribe(arg)]
        if text.startswith("订阅 "):
            return [self._subscribe(text[3:].strip())]

        arg = self.cmd_arg(text, "/unsubscribe")
        if arg is not None:
            return [self._unsubscribe(arg)]
        if text.startswith("退订"):
            return [self._unsubscribe(text[2:].strip())]

        arg = self.cmd_arg(text, "/feeds")
        if arg is not None or text.startswith("订阅列表"):
            return [self._feeds_reply()]

        arg = self.cmd_arg(text, "/fetch")
        if arg is not None or text.startswith("抓取"):
            return [self._fetch_reply()]

        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📡 订阅列表", {"action": "feeds"})
        kb.row("🔄 立即抓取", {"action": "fetch"}, style="primary")
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _feeds_reply(self):
        """订阅列表：每个源挂「抓取 / 退订」按钮。"""
        feeds = self._feeds()
        if not feeds:
            kb = self.kb()
            kb.row("➕ 添加订阅", {"action": "subscribe"})
            return self.reply_kb("暂无订阅。用「订阅 <url> [关键词]」添加。", kb)
        lines = ["📡 订阅列表："]
        kb = self.kb()
        for f in feeds:
            kws = f"，关键词：{'、'.join(f['data']['keywords'])}" if f["data"]["keywords"] else ""
            lines.append(f"  #{f['id']} {f['data']['url']}{kws}")
            kb.row(f"🔄 抓取 #{f['id']}", {"action": "fetch_one", "id": str(f["id"])},
                   f"🗑️ 退订 #{f['id']}", {"action": "unsubscribe", "id": str(f["id"])})
        kb.row("🔄 全部抓取", {"action": "fetch"}, style="primary")
        return self.reply_kb("\n".join(lines), kb)

    def _fetch_reply(self):
        """抓取结果：命中关键词的条目高亮，并给出跳转按钮。"""
        outputs = self.fetch_all()
        text = "\n\n".join(outputs)
        kb = self.kb()
        kb.row("📡 订阅列表", {"action": "feeds"})
        kb.row("🔄 再次抓取", {"action": "fetch"})
        return self.reply_kb(text, kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "feeds":
            return [self._feeds_reply()]
        if action == "fetch":
            return [self._fetch_reply()]
        if action == "fetch_one":
            rid = args[0] if args else ""
            feed = next((f for f in self._feeds() if str(f["id"]) == rid), None)
            if not feed:
                return [self.reply_text("订阅不存在。")]
            items, err = self._fetch_one(feed)
            if err:
                return [self.reply_text(f"⚠️ 抓取失败：{err}")]
            new = [it for it in items if it.get("id") and not self.db.get_kv(f"rss_seen:{feed['id']}:{it['id']}")]
            for it in new:
                self.db.set_kv(f"rss_seen:{feed['id']}:{it['id']}", now_iso())
            if not new:
                return [self.reply_text(f"✅ {feed['data']['url']} 无新条目。")]
            lines = [f"📰 {feed['data']['url']} 新增 {len(new)} 条："]
            for it in new[:5]:
                lines.append(f"  · {truncate(it['title'], 50)}")
            kb = self.kb()
            kb.row("📡 订阅列表", {"action": "feeds"})
            return self.reply_kb("\n".join(lines), kb)
        if action == "unsubscribe":
            rid = args[0] if args else ""
            for f in self._feeds():
                if str(f["id"]) == rid:
                    self.db.delete_record(f["id"])
                    return [self._feeds_reply()]
            return [self.reply_text("未找到该订阅。")]
        if action == "subscribe":
            return [self.reply_text("请发送：订阅 https://example.com/feed.xml 关键词1,关键词2")]
        return [self.reply_text("未知操作。")]

    # ------------------------------------------------------------ 订阅管理
    def _subscribe(self, arg: str) -> Outbound:
        parts = arg.split(None, 1)
        url = parts[0]
        keywords = []
        if len(parts) > 1:
            keywords = [k.strip() for k in re.split(r"[,，]", parts[1]) if k.strip()]
        existing = self._feeds()
        for f in existing:
            if f["data"]["url"] == url:
                return self.reply_text(f"该源已订阅（#{f['id']}）。")
        fid = self.db.add_record(self.bot_id, "feed", {"url": url, "keywords": keywords})
        kws = f"，关键词过滤：{'、'.join(keywords)}" if keywords else ""
        kb = self.kb()
        kb.row("🔄 立即抓取", {"action": "fetch"}, style="primary")
        kb.row("📡 订阅列表", {"action": "feeds"})
        return self.reply_kb(f"✅ 已订阅 #{fid} {url}{kws}\n点「立即抓取」拉一次，或发送「抓取」。", kb)

    def _unsubscribe(self, arg: str) -> Outbound:
        for f in self._feeds():
            if str(f["id"]) == arg or f["url"] == arg:
                self.db.delete_record(f["id"])
                return self.reply_text(f"已退订 {f['data']['url']}")
        return self.reply_text("未找到该订阅。")

    def _feeds(self) -> list[dict]:
        return self.db.find_records(bot=self.bot_id, type="feed", order="id ASC", limit=100)

    def _list_feeds(self) -> str:
        feeds = self._feeds()
        if not feeds:
            return "暂无订阅。用「订阅 <url> [关键词]」添加。"
        lines = ["📡 订阅列表："]
        for f in feeds:
            kws = f"，关键词：{'、'.join(f['data']['keywords'])}" if f["data"]["keywords"] else ""
            lines.append(f"  #{f['id']} {f['data']['url']}{kws}")
        return "\n".join(lines)

    # ------------------------------------------------------------ 抓取
    def _fetch_one(self, feed: dict) -> tuple[list[dict], str | None]:
        url = feed["data"]["url"]
        try:
            if url in self.mock_feeds:
                xml_text = self.mock_feeds[url]
            elif url.startswith(("http://", "https://")):
                req = urlrequest.Request(url, headers={"User-Agent": "BotSuiteRSS/1.0"})
                with urlrequest.urlopen(req, timeout=10) as resp:
                    xml_text = resp.read().decode("utf-8", errors="replace")
            else:
                return [], f"未知信息源：{url}（沙盒请用 register_mock_feed 注册样本）"
            return parse_feed(xml_text), None
        except (URLError, ValueError, OSError) as e:
            return [], f"{type(e).__name__}: {e}"

    def fetch_all(self) -> list[str]:
        """抓取全部订阅：去重入库，命中关键词 => 高优。返回推送文本列表。"""
        self._fetch_count += 1
        outputs = []
        for feed in self._feeds():
            items, err = self._fetch_one(feed)
            if err:
                outputs.append(f"⚠️ 抓取 {feed['data']['url']} 失败：{err}")
                continue
            keywords = feed["data"].get("keywords") or []
            new_items = []
            for it in items:
                guid = it.get("id") or it.get("link") or it.get("title")
                if not guid:
                    continue
                seen = self.db.get_kv(f"rss_seen:{feed['id']}:{guid}")
                if seen:
                    continue
                self.db.set_kv(f"rss_seen:{feed['id']}:{guid}", now_iso())
                hit = [k for k in keywords if k.lower() in f"{it['title']} {it['summary']}".lower()]
                new_items.append({**it, "hit": hit})
            if not new_items:
                outputs.append(f"✅ {feed['data']['url']} 无新条目。")
                continue
            high = [it for it in new_items if it["hit"]]
            normal = [it for it in new_items if not it["hit"]]
            lines = [f"📰 {feed['data']['url']} 新增 {len(new_items)} 条："]
            for it in high:
                lines.append(f"  🔴 [高优·命中{'、'.join(it['hit'])}] {truncate(it['title'], 50)}\n      {truncate(it['summary'], 70)}")
            for it in normal[:5]:
                lines.append(f"  · {truncate(it['title'], 50)}")
            if len(normal) > 5:
                lines.append(f"  … 等共 {len(normal)} 条普通更新")
            outputs.append("\n".join(lines))
        if not outputs:
            outputs.append("暂无订阅源。")
        return outputs

    # ------------------------------------------------------------ 定时任务
    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "rss_fetch", "desc": f"每 {self.fetch_interval_min} 分钟抓取订阅源并推送高优更新"}]

    def scheduled(self, now=None) -> list[Outbound]:
        outs = []
        for text in self.fetch_all():
            outs.append(self.reply_text(text))
        return outs
