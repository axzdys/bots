"""统一引导：把工作区根目录与 packages/core 加入 sys.path，并加载 .env。

所有入口（start.py / run_all_tests.py / apps/web-console/server.py / tests）
都应最先 `import bootstrap`。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

for p in (str(ROOT), str(ROOT / "packages" / "core")):
    if p not in sys.path:
        sys.path.insert(0, p)


def load_env(path: Path | None = None) -> None:
    """极简 .env 解析：KEY=VALUE，# 注释，已存在的环境变量不覆盖。"""
    path = path or ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip())


load_env()
