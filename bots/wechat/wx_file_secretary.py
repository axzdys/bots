"""wx-file-secretary：文件元信息归档重命名、分类索引与关键词检索。"""
import os
import re
import shutil
from datetime import date
from pathlib import Path

from core.utils import truncate
from .wx_base import WxBot

CATEGORY_MAP = [
    ("文档", {".pdf", ".doc", ".docx", ".txt", ".md", ".xls", ".xlsx", ".ppt", ".pptx", ".csv"}),
    ("图片", {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".bmp", ".svg"}),
    ("音视频", {".mp3", ".mp4", ".mkv", ".mov", ".wav", ".flac", ".m4a", ".avi", ".webm"}),
    ("压缩包", {".zip", ".rar", ".7z", ".tar", ".gz"}),
    ("代码", {".py", ".js", ".ts", ".java", ".go", ".c", ".cpp", ".h", ".html", ".css", ".sh", ".sql", ".json", ".yaml", ".yml"}),
]


def categorize(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for cat, exts in CATEGORY_MAP:
        if ext in exts:
            return cat
    return "其他"


def sanitize(name: str) -> str:
    name = re.sub(r"\s+", "_", name.strip())
    return re.sub(r'[<>:"/\\|?*]', "_", name)


class WxFileSecretary(WxBot):
    bot_id = "wx-file-secretary"
    name = "文件归档秘书"
    description = "自动重命名归档 + 分类索引 + 关键词检索"
    help_text = (
        "📁 文件秘书：\n"
        "· 归档 <文件路径> [项目=xxx]      预览归档方案（自动重命名+分类，不动文件）\n"
        "· 归档执行 <文件路径> [项目=xxx]  真实移动到归档目录\n"
        "· 检索 <关键词>                  检索历史文件索引\n"
        "· 文件列表 [分类]                 浏览已归档索引\n"
        "· 归档规则                        查看重命名与分类规则"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None):
        super().__init__(db, bus, cfg)
        self.archive_root = self.cfg.get("archive_root") or "./data/archive"

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("归档执行"):
            return [self._archive(text[4:].strip(), execute=True)]
        if text.startswith("归档"):
            return [self._archive(text[2:].strip(), execute=False)]
        if text.startswith("检索"):
            return [self.reply_text(self._search(text[2:].strip()))]
        if text.startswith("文件列表"):
            return [self.reply_text(self._list(text[4:].strip()))]
        if text.startswith("归档规则"):
            return [self.reply_text(self.rules())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 归档
    def plan_name(self, path: str, project: str = "") -> dict:
        p = Path(path)
        original = p.name
        category = categorize(original)
        stem = sanitize(p.stem)
        today = date.today().strftime("%Y%m%d")
        parts = [today, category]
        if project:
            parts.append(sanitize(project))
        parts.append(stem)
        new_name = "_".join(parts) + p.suffix.lower()
        rel_dir = f"{category}/"
        return {
            "original": original, "original_path": str(p), "category": category,
            "new_name": new_name, "archive_dir": self.archive_root + "/" + category,
            "target_path": f"{self.archive_root}/{category}/{new_name}",
        }

    def _parse_archive_args(self, arg: str) -> tuple[str, str]:
        project = ""
        m = re.search(r"项目=(\S+)", arg)
        if m:
            project = m.group(1)
            arg = arg.replace(f"项目={project}", "").strip()
        return arg, project

    def _archive(self, arg: str, execute: bool):
        path, project = self._parse_archive_args(arg)
        if not path:
            return self.reply_text("用法：归档 <文件路径> [项目=xxx]")
        plan = self.plan_name(path, project)
        exists = os.path.exists(path)
        size = os.path.getsize(path) if exists else None
        if execute:
            if not exists:
                return self.reply_text(f"❌ 文件不存在：{path}")
            dest = Path(plan["target_path"])
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, dest)
            plan["original_path"] = plan["target_path"]
            action = "已归档移动"
        else:
            action = "归档方案预览" + ("（文件不存在，仅登记元信息）" if not exists else "")
        rid = self.db.add_record(self.bot_id, "file", {
            **plan, "project": project, "size": size,
            "indexed_at": date.today().isoformat(), "executed": execute,
        }, raw_text=f"{plan['original']} {plan['new_name']} {plan['category']} {project} {path}")
        return self.reply_text(
            f"🗂️ {action}（索引 #{rid}）\n"
            f"  原名：{plan['original']}\n  分类：{plan['category']}\n"
            f"  新名：{plan['new_name']}\n  目标：{plan['target_path']}"
        )

    def rules(self) -> str:
        cats = " ｜ ".join(f"{c}({','.join(sorted(e))})" for c, e in CATEGORY_MAP)
        return (
            "📐 归档规则：\n"
            f"  分类：{cats}\n  其他扩展名 → 其他\n"
            "  重命名：YYYYMMDD_分类_[项目_]原文件名（空格转下划线，非法字符过滤）\n"
            f"  归档目录：{self.archive_root}/<分类>/\n"
            "  「归档」为预览不动文件；「归档执行」才真实移动。"
        )

    # ------------------------------------------------------------ 检索
    def _search(self, kw: str) -> str:
        if not kw:
            return "用法：检索 <关键词>"
        rows = self.db.search_records(self.bot_id, kw, limit=10)
        if not rows:
            return f"未检索到与「{kw}」相关的文件。"
        lines = [f"🔍 检索到 {len(rows)} 个文件："]
        for r in rows:
            d = r["data"]
            lines.append(f"  #{r['id']} [{d['category']}] {d['new_name']}（原：{truncate(d['original'], 30)}）{r['highlight']}")
        return "\n".join(lines)

    def _list(self, category: str) -> str:
        rows = self.db.find_records(self.bot_id, "file", limit=200)
        if category:
            rows = [r for r in rows if r["data"]["category"] == category]
        if not rows:
            return "暂无文件索引。"
        lines = [f"📁 文件索引（{len(rows)}）："]
        for r in rows[:20]:
            d = r["data"]
            flag = "✅已移动" if d.get("executed") else "🧾仅登记"
            lines.append(f"  #{r['id']} [{d['category']}] {d['new_name']} {flag}")
        if len(rows) > 20:
            lines.append(f"  … 共 {len(rows)} 条")
        return "\n".join(lines)
