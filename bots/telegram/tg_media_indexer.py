"""tg-media-indexer：媒体库索引。

扫描本地目录，建立文件索引（路径/类型/大小/时间），提供：
- 类型分布与占用统计
- 重复文件检测（同大小 + 头部哈希）
- 大文件排行
索引结果落在 SQLite，可反复查询而不用重扫。
"""
import hashlib
import os
from datetime import date, datetime

from core.utils import truncate
from .tg_base import TgBot

MEDIA_EXT = {
    "图片": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".svg"},
    "视频": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v"},
    "音频": {".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg", ".opus"},
    "文档": {".pdf", ".epub", ".mobi", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md"},
    "压缩包": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"},
}


def kind_of(ext: str) -> str:
    ext = ext.lower()
    for kind, exts in MEDIA_EXT.items():
        if ext in exts:
            return kind
    return "其他"


def human_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f}{unit}" if unit != "B" else f"{int(size)}B"
        size /= 1024
    return f"{size:.1f}TB"


def head_hash(path: str, limit: int = 65536) -> str:
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read(limit)).hexdigest()
    except OSError:
        return ""


class TgMediaIndexer(TgBot):
    bot_id = "tg-media-indexer"
    name = "媒体库索引"
    description = "目录扫描、类型分布、重复文件检测、大文件排行"
    help_text = (
        "🗂 媒体库索引：\n"
        "· 索引 <目录>          扫描目录建立索引（最多 3000 个文件）\n"
        "· 索引统计             类型分布与占用空间\n"
        "· 重复文件             同大小+同哈希的重复项\n"
        "· 大文件 [N]           占用最大的 N 个文件（默认 10）"
    )
    commands = [
        ("index", "扫描目录建立索引"),
        ("stats", "索引统计"),
        ("dupes", "查找重复文件"),
        ("large", "查看大文件排行"),
    ]

    MAX_FILES = 3000

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/index")
        if arg is not None:
            return [self._index_reply(arg)]
        if text.startswith("索引 "):
            return [self._index_reply(text[3:].strip())]
        arg = self.cmd_arg(text, "/stats")
        if arg is not None:
            return [self._stats_reply()]
        arg = self.cmd_arg(text, "/dupes")
        if arg is not None:
            return [self._dupes_reply()]
        arg = self.cmd_arg(text, "/large")
        if arg is not None:
            return [self._large_reply()]
        if text.startswith("索引统计"):
            return [self._stats_reply()]
        if text.startswith("重复文件"):
            return [self._dupes_reply()]
        if text.startswith("大文件"):
            return [self._large_reply()]
        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📊 索引统计", {"action": "stats"})
        kb.row("🔁 重复文件", {"action": "dupes"})
        kb.row("💾 大文件", {"action": "large"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _index_reply(self, directory: str):
        kb = self.kb()
        kb.row("📊 索引统计", {"action": "stats"})
        # _scan 返回的是 Outbound，取其文本再包一层键盘
        out = self._scan(directory)
        return self.reply_kb(out.text, kb)

    def _stats_reply(self):
        kb = self.kb()
        kb.row("🔁 重复文件", {"action": "dupes"})
        kb.row("💾 大文件", {"action": "large"})
        return self.reply_kb(self._stats(), kb)

    def _dupes_reply(self):
        kb = self.kb()
        kb.row("📊 索引统计", {"action": "stats"})
        return self.reply_kb(self._duplicates(), kb)

    def _large_reply(self):
        kb = self.kb()
        kb.row("📊 索引统计", {"action": "stats"})
        return self.reply_kb(self._largest(5), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        if action == "stats":
            return [self._stats_reply()]
        if action == "dupes":
            return [self._dupes_reply()]
        if action == "large":
            return [self._large_reply()]
        return [self.reply_text("未知操作。")]

    # ------------------------------------------------------------ 扫描
    def _scan(self, path: str):
        if not path:
            return self.reply_text("用法：索引 ./downloads")
        root = os.path.abspath(os.path.expanduser(path))
        if not os.path.isdir(root):
            return self.reply_text(f"目录不存在：{root}")
        # 清掉上一轮索引
        old = self.db.find_records(self.bot_id, "media", limit=10000)
        for r in old:
            self.db.delete_record(r["id"])
        count = 0
        total = 0
        skipped = 0
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                if count >= self.MAX_FILES:
                    skipped += 1
                    continue
                full = os.path.join(dirpath, name)
                try:
                    st = os.stat(full)
                except OSError:
                    continue
                ext = os.path.splitext(name)[1].lower()
                self.db.add_record(self.bot_id, "media", {
                    "path": full, "name": name, "ext": ext, "kind": kind_of(ext),
                    "size": st.st_size, "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d"),
                })
                count += 1
                total += st.st_size
        self.db.set_kv("media_root", root)
        self.db.set_kv("media_scanned", date.today().isoformat())
        tail = f"\n⚠️ 超过 {self.MAX_FILES} 个上限，还有 {skipped} 个未索引。" if skipped else ""
        return self.reply_text(
            f"🗂 索引完成：{count} 个文件，共 {human_size(total)}\n"
            f"   目录：{root}{tail}"
        )

    # ------------------------------------------------------------ 查询
    def _rows(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "media", limit=self.MAX_FILES)

    def _stats(self) -> str:
        rows = self._rows()
        if not rows:
            return "还没有索引。发「索引 ./downloads」开始扫描。"
        by_kind: dict[str, list[int]] = {}
        for r in rows:
            d = r["data"]
            slot = by_kind.setdefault(d.get("kind") or "其他", [0, 0])
            slot[0] += 1
            slot[1] += int(d.get("size") or 0)
        total_size = sum(v[1] for v in by_kind.values())
        root = self.db.get_kv("media_root", "-")
        lines = [f"🗂 媒体库统计（{len(rows)} 个文件，{human_size(total_size)}）",
                 f"   目录：{root}"]
        for kind, (n, size) in sorted(by_kind.items(), key=lambda x: -x[1][1]):
            pct = round(size / total_size * 100) if total_size else 0
            bar = "█" * max(1, pct // 5)
            lines.append(f"  {kind:<4} {n:>5} 个  {human_size(size):>9}  {bar} {pct}%")
        # 扩展名 Top5
        ext_count: dict[str, int] = {}
        for r in rows:
            e = r["data"].get("ext") or "(无)"
            ext_count[e] = ext_count.get(e, 0) + 1
        top = sorted(ext_count.items(), key=lambda x: -x[1])[:5]
        lines.append("  常见类型：" + "、".join(f"{e}×{n}" for e, n in top))
        return "\n".join(lines)

    def _duplicates(self) -> str:
        rows = self._rows()
        if not rows:
            return "还没有索引。先发「索引 ./目录」。"
        # 先按大小分组，只在同大小组内算哈希，避免全量读文件
        by_size: dict[int, list[dict]] = {}
        for r in rows:
            size = int(r["data"].get("size") or 0)
            if size <= 0:
                continue
            by_size.setdefault(size, []).append(r)
        groups: list[list[dict]] = []
        for size, items in by_size.items():
            if len(items) < 2:
                continue
            by_hash: dict[str, list[dict]] = {}
            for r in items:
                h = head_hash(r["data"]["path"])
                if not h:
                    continue
                by_hash.setdefault(h, []).append(r)
            for h, same in by_hash.items():
                if len(same) >= 2:
                    groups.append(same)
        if not groups:
            return f"🗂 检查了 {len(rows)} 个文件，没有发现重复。"
        wasted = sum(int(g[0]["data"]["size"]) * (len(g) - 1) for g in groups)
        lines = [f"🗂 发现 {len(groups)} 组重复，可回收 {human_size(wasted)}："]
        for g in sorted(groups, key=lambda x: -int(x[0]["data"]["size"]))[:10]:
            size = human_size(int(g[0]["data"]["size"]))
            lines.append(f"  · {g[0]['data']['name']}（{size} × {len(g)} 份）")
            for r in g[:3]:
                lines.append(f"      {truncate(r['data']['path'], 58)}")
        if len(groups) > 10:
            lines.append(f"  …还有 {len(groups) - 10} 组")
        return "\n".join(lines)

    def _largest(self, n: int) -> str:
        rows = sorted(self._rows(), key=lambda r: -int(r["data"].get("size") or 0))[:max(1, min(n, 50))]
        if not rows:
            return "还没有索引。先发「索引 ./目录」。"
        lines = [f"🗂 最大的 {len(rows)} 个文件："]
        for i, r in enumerate(rows, 1):
            d = r["data"]
            lines.append(f"  {i:>2}. {human_size(int(d.get('size') or 0)):>9}  {truncate(d.get('name', ''), 40)}")
            lines.append(f"      {truncate(d.get('path', ''), 66)}")
        return "\n".join(lines)
