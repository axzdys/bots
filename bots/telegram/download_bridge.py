"""外部下载器桥接与本地媒体接入。

- 命令模板占位符替换：{url} {out_dir}（示例：yt-dlp -o "{out_dir}/%(title)s.%(ext)s" {url}）
- 沙盒默认 dry-run（只展示将执行的命令），显式 allow_exec=True 才真实执行
- scan_local_media：扫描本地目录媒体文件（按扩展名归类），供批量入队转发
"""
import re
import shlex
import subprocess
from pathlib import Path

MEDIA_EXT_MAP = {
    ".jpg": "photo", ".jpeg": "photo", ".png": "photo", ".webp": "photo", ".heic": "photo",
    ".mp4": "video", ".mkv": "video", ".mov": "video", ".avi": "video", ".webm": "video",
    ".pdf": "document", ".zip": "document", ".rar": "document", ".7z": "document",
    ".doc": "document", ".docx": "document", ".xls": "document", ".xlsx": "document",
    ".txt": "document", ".epub": "document",
    ".ogg": "voice", ".oga": "voice", ".opus": "voice",
    ".mp3": "audio", ".m4a": "audio", ".flac": "audio", ".wav": "audio",
    ".gif": "animation",
}

PLACEHOLDER_RE = re.compile(r"\{(url|out_dir)\}")


class DownloadBridge:
    def __init__(self, cmd_template: str = "", out_dir: str = "./downloads",
                 timeout_sec: int = 1800, allow_exec: bool = False):
        self.cmd_template = cmd_template or ""
        self.out_dir = str(out_dir)
        self.timeout_sec = int(timeout_sec)
        self.allow_exec = allow_exec

    @property
    def enabled(self) -> bool:
        return bool(self.cmd_template.strip())

    def build_command(self, url: str) -> list[str] | None:
        """按模板构造 argv；无 {url} 占位符时追加到末尾。"""
        tpl = self.cmd_template.strip()
        if not tpl:
            return None
        if "{url}" not in tpl:
            tpl = tpl + " {url}"
        rendered = tpl.replace("{out_dir}", self.out_dir).replace("{url}", url)
        return shlex.split(rendered, posix=True)

    def dry_run(self, url: str) -> dict:
        argv = self.build_command(url)
        if not argv:
            return {"ok": False, "error": "未配置外部下载器命令模板（TG_DOWNLOAD_CMD）"}
        return {"ok": True, "url": url, "argv": argv, "command": " ".join(argv), "out_dir": self.out_dir, "executed": False}

    def run(self, url: str) -> dict:
        """真实执行外部下载器（仅 allow_exec=True 时）。"""
        argv = self.build_command(url)
        if not argv:
            return {"ok": False, "error": "未配置外部下载器命令模板（TG_DOWNLOAD_CMD）"}
        if not self.allow_exec:
            d = self.dry_run(url)
            d["note"] = "沙盒模式未真实执行（设置 TG_DOWNLOAD_CMD 且 allow_exec 后生效）"
            return d
        Path(self.out_dir).mkdir(parents=True, exist_ok=True)
        try:
            proc = subprocess.run(argv, capture_output=True, text=True, timeout=self.timeout_sec, shell=False)
            return {"ok": proc.returncode == 0, "url": url, "command": " ".join(argv),
                    "returncode": proc.returncode, "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:],
                    "executed": True}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"下载超时（>{self.timeout_sec}s）", "executed": True}
        except FileNotFoundError as e:
            return {"ok": False, "error": f"下载器程序不存在: {e}", "executed": True}

    def scan_local_media(self, directory: str | Path, recursive: bool = True) -> list[dict]:
        """扫描本地媒体目录 -> 可入队列表（按扩展名归类媒体类型）。"""
        root = Path(directory)
        if not root.exists():
            raise FileNotFoundError(f"目录不存在: {root}")
        globber = root.rglob("*") if recursive else root.glob("*")
        items = []
        for p in sorted(globber):
            if not p.is_file():
                continue
            mtype = MEDIA_EXT_MAP.get(p.suffix.lower())
            if not mtype:
                continue
            items.append({
                "path": str(p),
                "name": p.name,
                "media_type": mtype,
                "size": p.stat().st_size,
            })
        return items

    def enqueue_local_dir(self, queue, directory: str | Path, source: str = "local_dir") -> dict:
        """把本地目录媒体批量入队。返回统计。"""
        files = self.scan_local_media(directory)
        items = [{
            "source": source,
            "msg_id": i + 1,
            "sort_key": i + 1,
            "text": f["name"],
            "media_type": f["media_type"],
            "media_path": f["path"],
            "media_exists": True,
            "meta": {"size": f["size"]},
        } for i, f in enumerate(files)]
        ids = queue.enqueue(items) if items else []
        return {"found": len(files), "enqueued": len(ids), "files": files}
