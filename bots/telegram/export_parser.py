"""Telegram 聊天记录导出包（Telegram Desktop result.json）解析与筛选。

解析字段约定（对齐 Telegram Desktop 真实导出格式）：
- photo                -> photo（含贴纸：sticker_emoji + photo）
- animation            -> animation
- media_type=video_file/video_message/round_video_message -> video（file 字段）
- media_type=voice_message      -> voice（file 字段）
- media_type=audio_file         -> audio（file 字段）
- file + mime_type              -> document
- text: str 或 [{type, text}] 数组
- type=service 系统消息默认跳过
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SERVICE_TYPES = {"service"}
MEDIA_TYPES = ("photo", "video", "document", "voice", "audio", "animation", "sticker", "text")


@dataclass
class ParsedMessage:
    msg_id: int
    date: str            # YYYY-MM-DD
    sender: str
    text: str
    media_type: str      # photo/video/document/voice/audio/animation/sticker/text
    media_path: str | None    # 相对导出包根目录
    media_exists: bool
    raw: dict = field(repr=False, default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "msg_id": self.msg_id, "date": self.date, "sender": self.sender,
            "text": self.text, "media_type": self.media_type,
            "media_path": self.media_path, "media_exists": self.media_exists,
        }


@dataclass
class ExportFilter:
    media_types: set | None = None   # {"photo","video",...}
    id_min: int | None = None
    id_max: int | None = None
    date_from: str | None = None     # YYYY-MM-DD
    date_to: str | None = None
    keyword: str | None = None       # 大小写不敏感子串

    def to_dict(self) -> dict:
        return {
            "media_types": sorted(self.media_types) if self.media_types else None,
            "id_min": self.id_min, "id_max": self.id_max,
            "date_from": self.date_from, "date_to": self.date_to,
            "keyword": self.keyword,
        }


def extract_text(raw_text) -> str:
    """result.json 的 text 字段：str 或 [str | {type, text}] 混合数组。"""
    if raw_text is None:
        return ""
    if isinstance(raw_text, str):
        return raw_text.strip()
    if isinstance(raw_text, list):
        parts = []
        for item in raw_text:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text", "")))
        return "".join(parts).strip()
    return str(raw_text)


def detect_media(msg: dict) -> tuple[str, str | None]:
    """从导出消息中识别媒体类型与相对路径。"""
    if msg.get("sticker_emoji"):
        return "sticker", msg.get("photo") or msg.get("file")
    if msg.get("animation"):
        return "animation", msg.get("animation")
    media_type = (msg.get("media_type") or "").lower()
    if media_type in ("video_file", "video_message", "round_video_message"):
        return "video", msg.get("file") or msg.get("photo")
    if media_type == "voice_message":
        return "voice", msg.get("file")
    if media_type == "audio_file":
        return "audio", msg.get("file")
    if msg.get("file"):
        return "document", msg.get("file")
    if msg.get("photo"):
        return "photo", msg.get("photo")
    return "text", None


class ExportPackage:
    """一个导出包目录（含 result.json 与 files/）。"""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.result_path = self.root / "result.json"
        if not self.result_path.exists():
            raise FileNotFoundError(f"导出包缺少 result.json: {self.root}")

    def parse(self) -> list[ParsedMessage]:
        data = json.loads(self.result_path.read_text(encoding="utf-8"))
        out: list[ParsedMessage] = []
        for msg in data.get("messages", []):
            if msg.get("type") in SERVICE_TYPES:
                continue
            mtype, mpath = detect_media(msg)
            exists = False
            if mpath:
                exists = (self.root / mpath).exists()
            date_str = str(msg.get("date", ""))[:10]
            out.append(ParsedMessage(
                msg_id=int(msg.get("id", 0)),
                date=date_str,
                sender=str(msg.get("from") or msg.get("actor") or ""),
                text=extract_text(msg.get("text")),
                media_type=mtype,
                media_path=mpath,
                media_exists=exists,
                raw=msg,
            ))
        out.sort(key=lambda m: m.msg_id)
        return out

    # -- 元信息
    def meta(self) -> dict:
        data = json.loads(self.result_path.read_text(encoding="utf-8"))
        return {"name": data.get("name"), "type": data.get("type"), "id": data.get("id"),
                "message_count": len(data.get("messages", []))}


def apply_filter(messages: list[ParsedMessage], f: ExportFilter) -> tuple[list[ParsedMessage], dict]:
    """按媒体类型 / ID 范围 / 日期范围 / 关键词筛选，输出统计与缺失文件预览。"""
    selected = []
    for m in messages:
        if f.media_types and m.media_type not in f.media_types:
            continue
        if f.id_min is not None and m.msg_id < f.id_min:
            continue
        if f.id_max is not None and m.msg_id > f.id_max:
            continue
        if f.date_from and m.date < f.date_from:
            continue
        if f.date_to and m.date > f.date_to:
            continue
        if f.keyword and f.keyword.lower() not in m.text.lower():
            continue
        selected.append(m)

    by_type: dict[str, int] = {}
    missing_files: list[str] = []
    for m in selected:
        by_type[m.media_type] = by_type.get(m.media_type, 0) + 1
        if m.media_path and not m.media_exists:
            missing_files.append(m.media_path)

    stats = {
        "parsed": len(messages),
        "selected": len(selected),
        "by_type": by_type,
        "missing_count": len(missing_files),
        "missing_files": missing_files,
        "preview": [m.to_dict() for m in selected[:8]],
    }
    return selected, stats


def filter_from_expr(expr: str) -> ExportFilter:
    """解析筛选表达式：type=photo,video id=100-200 from=2025-09-01 to=2025-10-31 kw=教程"""
    f = ExportFilter()
    type_alias = {
        "图片": "photo", "照片": "photo", "photo": "photo",
        "视频": "video", "video": "video",
        "文档": "document", "文件": "document", "document": "document", "doc": "document",
        "语音": "voice", "voice": "voice",
        "音频": "audio", "audio": "audio",
        "动图": "animation", "gif": "animation", "animation": "animation",
        "贴纸": "sticker", "sticker": "sticker",
        "文本": "text", "text": "text",
    }
    for part in re.split(r"\s+", (expr or "").strip()):
        if not part or "=" not in part:
            continue
        key, _, val = part.partition("=")
        key, val = key.lower().strip(), val.strip()
        if key in ("type", "类型"):
            f.media_types = {type_alias.get(v.lower(), v.lower()) for v in val.split(",") if v.strip()}
        elif key in ("id", "消息"):
            m = re.match(r"^(\d*)(-)?(\d*)$", val)
            if m and (m.group(1) or m.group(3)):
                f.id_min = int(m.group(1)) if m.group(1) else None
                f.id_max = int(m.group(3)) if m.group(3) else None
        elif key in ("from", "起", "from_date", "开始"):
            f.date_from = val[:10]
        elif key in ("to", "止", "to_date", "结束"):
            f.date_to = val[:10]
        elif key in ("kw", "keyword", "关键词"):
            f.keyword = val
    return f


def to_queue_items(messages: list[ParsedMessage], source: str) -> list[dict]:
    """把筛选结果转换为转发队列入队项。"""
    items = []
    for m in messages:
        items.append({
            "source": source,
            "msg_id": m.msg_id,
            "sort_key": m.msg_id,
            "text": m.text,
            "media_type": m.media_type if m.media_type != "text" else None,
            "media_path": m.media_path,
            "media_exists": m.media_exists,
            "meta": {"date": m.date, "sender": m.sender},
        })
    return items
