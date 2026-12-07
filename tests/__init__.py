"""测试包初始化：把真实 .env 与测试进程隔离。

背景：`bootstrap.load_env()` 使用 setdefault 语义，会在 import 时把工作区 `.env`
的配置灌进 os.environ。这带来两个后果：

1. 用户通过控制台保存的真实配置（如 FEISHU_MODE=openapi）会让断言「默认是本地
   模拟模式」的用例失败——测试结果依赖机器状态，不可复现；
2. 更危险的是反向污染：`/api/config/save` 的测试会往 `.env` 写入
   `TELEGRAM_MODE=botapi` 之类的值，把用户的真实配置改掉。

因此这里在 bootstrap 加载完成后，把 `.env` 提供的键从进程环境里摘掉，让测试
跑在「全默认配置」下；写 .env 的用例则改用临时文件（见 test_web_api）。
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bootstrap  # noqa: E402,F401  触发 .env 加载，之后才能定向清除

DOTENV_BACKUP: dict[str, str] = {}
_env_path = ROOT / ".env"
if _env_path.exists():
    for _line in _env_path.read_text(encoding="utf-8").splitlines():
        _s = _line.strip()
        if not _s or _s.startswith("#") or "=" not in _s:
            continue
        _key = _s.partition("=")[0].strip()
        _val = os.environ.pop(_key, None)
        if _val is not None:
            DOTENV_BACKUP[_key] = _val
