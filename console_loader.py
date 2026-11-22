"""加载 apps/web-console/server.py（目录名含连字符，无法常规 import）。"""
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_console_server_module():
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import bootstrap  # noqa: F401  确保 sys.path 与 .env 就绪

    spec = importlib.util.spec_from_file_location(
        "botsuite_console_server", ROOT / "apps" / "web-console" / "server.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
