"""构造 Telegram Desktop 导出包测试样例。

生成的导出包覆盖：纯文本、链接数组文本、photo / video / document / voice /
audio / animation / sticker 混合媒体、service 消息，并故意让 3 个媒体文件
缺失（video_2.mp4、backup.zip、sticker.webp），用于验收「解析 -> 筛选 ->
入队前缺失文件预览统计」与发送阶段跳过逻辑。

直接运行：python samples/make_sample_export.py
或代码调用：from samples.make_sample_export import ensure_sample_package
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "samples" / "export_package"

MESSAGES = [
    {"id": 101, "type": "service", "date": "2025-09-01T10:00:00", "date_unixtime": "1756711200",
     "action": "pin_message", "actor": "频道管理员", "actor_id": "UserAdmin"},
    {"id": 102, "type": "message", "date": "2025-09-01T10:05:00", "date_unixtime": "1756711500",
     "from": "频道管理员", "from_id": "UserAdmin",
     "text": "【教程】域名监控与临期预警搭建完整教程，配套脚本在置顶"},
    {"id": 103, "type": "message", "date": "2025-09-03T12:30:00", "date_unixtime": "1756878600",
     "from": "资源 bot", "from_id": "UserBot",
     "text": [{"type": "plain", "text": "本期精选文章合集 "},
              {"type": "link", "text": "https://example.com/articles/2025-09"}],
     "photo": "files/photo_1@2025-09-03.jpg", "width": 1280, "height": 720},
    {"id": 104, "type": "message", "date": "2025-09-10T09:00:00", "date_unixtime": "1757485200",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "周报模板分享",
     "photo": "files/photo_2@2025-09-10.jpg", "width": 800, "height": 600},
    {"id": 105, "type": "message", "date": "2025-09-15T20:00:00", "date_unixtime": "1757947200",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "部署实录视频",
     "media_type": "video_file", "file": "files/video_1@2025-09-15.mp4",
     "mime_type": "video/mp4", "file_size": "104857600", "duration_seconds": 1834,
     "thumbnail": "files/video_1_thumbnail.jpg"},
    {"id": 106, "type": "message", "date": "2025-09-20T15:00:00", "date_unixtime": "1758370800",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "机房巡检记录视频（文件已损坏重传过）",
     "media_type": "video_file", "file": "files/video_2@2025-09-20.mp4",
     "mime_type": "video/mp4", "file_size": "209715200", "duration_seconds": 3605},
    {"id": 107, "type": "message", "date": "2025-10-02T11:00:00", "date_unixtime": "1759393200",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "服务器资产盘点报告 PDF",
     "file": "files/asset_report_2025Q3.pdf", "mime_type": "application/pdf",
     "file_name": "asset_report_2025Q3.pdf", "file_size": "2048000"},
    {"id": 108, "type": "message", "date": "2025-10-05T14:20:00", "date_unixtime": "1759664400",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "整站备份压缩包",
     "file": "files/backup.zip", "mime_type": "application/zip",
     "file_name": "backup.zip", "file_size": "524288000"},
    {"id": 109, "type": "message", "date": "2025-10-12T08:45:00", "date_unixtime": "1760249100",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "语音讲解：灾备方案要点",
     "media_type": "voice_message", "file": "files/audio_2025-10-12.ogg",
     "mime_type": "audio/ogg", "file_size": "1024000", "duration_seconds": 145},
    {"id": 110, "type": "message", "date": "2025-10-18T16:00:00", "date_unixtime": "1760793600",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "加载动画演示",
     "animation": "files/loading_anim.gif", "mime_type": "image/gif",
     "file_name": "loading_anim.gif", "file_size": "512000"},
    {"id": 111, "type": "message", "date": "2025-10-25T10:10:00", "date_unixtime": "1761365400",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "🎉🎉🎉", "sticker_emoji": "🎉", "photo": "files/sticker_party.webp"},
    {"id": 112, "type": "message", "date": "2025-11-01T09:30:00", "date_unixtime": "1761970200",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "背景音乐素材包",
     "media_type": "audio_file", "file": "files/bgm_pack.mp3",
     "mime_type": "audio/mpeg", "file_name": "bgm_pack.mp3", "file_size": "8388608"},
    {"id": 113, "type": "message", "date": "2025-11-08T19:00:00", "date_unixtime": "1762618800",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "运维巡检截图归档",
     "photo": "files/photo_3@2025-11-08.jpg", "width": 1920, "height": 1080},
    {"id": 114, "type": "message", "date": "2025-12-01T10:00:00", "date_unixtime": "1764573600",
     "from": "资源 bot", "from_id": "UserBot",
     "text": "12月资源清单已更新，关键词：域名 / 证书 / 监控"},
]

# (相对路径, 伪文件头)
FAKE_FILES = {
    "files/photo_1@2025-09-03.jpg": b"\xff\xd8\xff\xe0JFIF-fake-jpeg-content\n",
    "files/photo_2@2025-09-10.jpg": b"\xff\xd8\xff\xe0JFIF-fake-jpeg-content-2\n",
    "files/photo_3@2025-11-08.jpg": b"\xff\xd8\xff\xe0JFIF-fake-jpeg-content-3\n",
    "files/video_1@2025-09-15.mp4": b"\x00\x00\x00\x18ftypmp42-fake-video\n",
    "files/video_1_thumbnail.jpg": b"\xff\xd8\xff\xe0JFIF-thumb\n",
    "files/asset_report_2025Q3.pdf": b"%PDF-1.4\n%fake-pdf-content\n1 0 obj<</Type/Catalog>>endobj\ntrailer<<>>\n%%EOF\n",
    "files/audio_2025-10-12.ogg": b"OggS-fake-ogg\n",
    "files/loading_anim.gif": b"GIF89a-fake-gif\n",
    "files/bgm_pack.mp3": b"ID3-fake-mp3\n",
}
# 故意缺失：files/video_2@2025-09-20.mp4, files/backup.zip, files/sticker_party.webp


def ensure_sample_package(target_dir: Path | None = None, force: bool = False) -> Path:
    """生成样例导出包；已存在且非 force 时跳过。返回导出包根目录。"""
    target = Path(target_dir or DEFAULT_DIR)
    result_json = target / "result.json"
    if result_json.exists() and not force:
        return target
    (target / "files").mkdir(parents=True, exist_ok=True)
    result_json.write_text(
        json.dumps(
            {"name": "受限资源频道", "type": "public_supergroup", "id": 987654321, "messages": MESSAGES},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    for rel, content in FAKE_FILES.items():
        p = target / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
    return target


if __name__ == "__main__":
    d = ensure_sample_package(force=True)
    n_json = len(list(d.glob("*.json")))
    n_files = sum(1 for f in (d / "files").iterdir() if f.is_file())
    print(f"样例导出包已生成: {d}")
    print(f"  result.json 消息数: {len(MESSAGES)}")
    print(f"  实际媒体文件: {n_files} 个（缺失 3 个）")
    print(f"  目录大小: {sum(os.path.getsize(f) for f in d.rglob('*') if f.is_file())} bytes")
