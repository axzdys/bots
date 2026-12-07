"""tg-link-toolbox：链接工具箱。

- 清洗：去掉 utm_* / fbclid / gclid / spm 等跟踪参数，保留有效参数
- 提取：从一段文本里捞出所有链接并去重
- 短链：本地生成短码（不依赖外部服务），用「展开」还原
- 统计：按域名汇总出现频次
"""
import hashlib
import re
from .tg_base import TgBot
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


URL_RE = re.compile(r"https?://[^\s<>\"'）)】\]，。；、！？]+", re.IGNORECASE)

# 常见跟踪参数（前缀匹配）
TRACK_PREFIXES = ("utm_", "pk_", "mtm_", "hsa_", "matomo_")
TRACK_EXACT = {
    "fbclid", "gclid", "gclsrc", "dclid", "msclkid", "yclid", "twclid",
    "spm", "scm", "ref", "ref_src", "ref_url", "referrer", "share_source",
    "from", "source", "src", "campaign", "aff_id", "affiliate_id", "click_id",
    "igshid", "si", "_hsenc", "_hsmi", "vero_id", "wickedid",
}


def clean_url(url: str) -> tuple[str, list[str]]:
    """返回（清洗后的 URL，被移除的参数名列表）。"""
    parsed = urlparse(url)
    kept, removed = [], []
    for k, v in parse_qsl(parsed.query, keep_blank_values=True):
        low = k.lower()
        if low in TRACK_EXACT or any(low.startswith(p) for p in TRACK_PREFIXES):
            removed.append(k)
        else:
            kept.append((k, v))
    new_query = urlencode(kept, doseq=True)
    cleaned = urlunparse((parsed.scheme, parsed.netloc, parsed.path,
                          parsed.params, new_query, ""))
    return cleaned, removed


class TgLinkToolbox(TgBot):
    bot_id = "tg-link-toolbox"
    name = "链接工具箱"
    description = "链接清洗去跟踪参数、批量提取、本地短链与域名统计"
    help_text = (
        "🔗 链接工具箱：\n"
        "· 清洗 <url>                去掉 utm/fbclid 等跟踪参数\n"
        "· 提取 <一段文本>            捞出全部链接并去重\n"
        "· 短链 <url>                生成本地短码（离线可用）\n"
        "· 展开 <短码>               还原原始链接\n"
        "· 链接统计                  按域名汇总收录过的链接"
    )
    commands = [
        ("clean", "清洗链接去掉跟踪参数"),
        ("extract", "提取文本中的所有链接"),
        ("short", "生成本地短码"),
        ("expand", "还原短码"),
        ("stats", "链接统计"),
    ]

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        for cmd, fn in (("/clean", self._clean), ("/extract", self._extract),
                        ("/short", self._shorten), ("/expand", self._expand)):
            arg = self.cmd_arg(text, cmd)
            if arg is not None:
                return [fn(arg)]
        arg = self.cmd_arg(text, "/stats")
        if arg is not None:
            return [self._stats_reply()]

        if text.startswith("清洗"):
            return [self._clean(text[2:].strip())]
        if text.startswith("提取"):
            return [self._extract(text[2:].strip())]
        if text.startswith("短链"):
            return [self._shorten(text[2:].strip())]
        if text.startswith("展开"):
            return [self._expand(text[2:].strip())]
        if text.startswith("链接统计"):
            return [self._stats_reply()]
        # 直接丢一个链接进来也当清洗
        if URL_RE.fullmatch(text):
            return [self._clean(text)]
        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("🧹 清洗链接", {"action": "noop"})
        kb.row("📊 链接统计", {"action": "stats"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _stats_reply(self):
        kb = self.kb()
        kb.row("🧹 清洗链接", {"action": "noop"})
        return self.reply_kb(self._stats(), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        if action == "stats":
            return [self._stats_reply()]
        return [self.reply_text("未知操作。")]

    def _clean(self, arg: str):
        url = arg.strip()
        if not url:
            return self.reply_text("用法：清洗 https://example.com/a?utm_source=x")
        if not URL_RE.match(url):
            return self.reply_text("这看起来不是 http(s) 链接。")
        cleaned, removed = clean_url(url)
        self.db.add_record(self.bot_id, "link", {
            "url": cleaned, "domain": urlparse(cleaned).netloc.lower().lstrip("www."),
            "added": date.today().isoformat(),
        })
        if not removed:
            return self.reply_text(f"🔗 没有跟踪参数，链接很干净：\n{cleaned}")
        return self.reply_text(
            f"🔗 已清洗（去掉 {len(removed)} 个参数：{', '.join(removed[:6])}）\n{cleaned}\n\n原长度 {len(url)} → {len(cleaned)}"
        )

    def _extract(self, arg: str):
        urls = list(dict.fromkeys(URL_RE.findall(arg or "")))
        if not urls:
            return self.reply_text("这段文字里没有找到链接。")
        lines = [f"🔗 提取到 {len(urls)} 个链接："]
        for i, u in enumerate(urls[:20], 1):
            lines.append(f"  {i}. {u}")
        if len(urls) > 20:
            lines.append(f"  …（还有 {len(urls) - 20} 个）")
        domains = {}
        for u in urls:
            d = urlparse(u).netloc.lower()
            domains[d] = domains.get(d, 0) + 1
        top = sorted(domains.items(), key=lambda x: -x[1])[:3]
        lines.append("域名分布：" + "、".join(f"{d}×{n}" for d, n in top))
        return self.reply_text("\n".join(lines))

    def _shorten(self, arg: str):
        url = arg.strip()
        if not URL_RE.match(url):
            return self.reply_text("用法：短链 https://example.com/很长的路径")
        code = hashlib.sha1(url.encode("utf-8")).hexdigest()[:6]
        existing = [r for r in self.db.find_records(self.bot_id, "shortlink", limit=500)
                    if r["data"].get("code") == code]
        if not existing:
            self.db.add_record(self.bot_id, "shortlink", {
                "code": code, "url": url, "created": date.today().isoformat(), "hits": 0,
            })
        return self.reply_text(
            f"🔗 短码：{code}\n"
            f"   原链接：{url}\n"
            f"   还原用「展开 {code}」\n"
            f"   提示：这是本地短码，不发请求；接入真实通道后可映射成 t.me 深链。"
        )

    def _expand(self, code: str):
        code = code.strip()
        if not code:
            return self.reply_text("用法：展开 abc123")
        hit = [r for r in self.db.find_records(self.bot_id, "shortlink", limit=500)
               if r["data"].get("code") == code]
        if not hit:
            return self.reply_text(f"没有短码「{code}」。")
        r = hit[0]
        self.db.update_record(r["id"], {"hits": int(r["data"].get("hits") or 0) + 1})
        return self.reply_text(f"🔗 {code} → {r['data']['url']}")

    def _stats(self) -> str:
        rows = self.db.find_records(self.bot_id, "link", limit=2000)
        if not rows:
            return "还没有收录链接。发「清洗 <url>」开始。"
        domains: dict[str, int] = {}
        for r in rows:
            d = r["data"].get("domain") or "未知"
            domains[d] = domains.get(d, 0) + 1
        top = sorted(domains.items(), key=lambda x: -x[1])[:8]
        lines = [f"🔗 链接统计（共 {len(rows)} 条，{len(domains)} 个域名）"]
        for d, n in top:
            bar = "█" * min(10, n)
            lines.append(f"  {d:<28} {bar} {n}")
        shortlinks = self.db.find_records(self.bot_id, "shortlink", limit=500)
        lines.append(f"\n短码 {len(shortlinks)} 个")
        return "\n".join(lines)
