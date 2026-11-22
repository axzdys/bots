"""一键启动：灌入演示数据 + 启动本地 Web 控制台。

用法：
    python start.py            # 使用 ./data/botsuite.db（已有数据则保留）
    python start.py --fresh    # 清空重建演示数据
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import bootstrap  # noqa: E402,F401

from console_loader import load_console_server_module  # noqa: E402

_console = load_console_server_module()
create_server = _console.create_server


def main():
    parser = argparse.ArgumentParser(description="统一机器人套件启动器")
    parser.add_argument("--fresh", action="store_true", help="重建数据库并重新灌入演示数据")
    parser.add_argument("--db", default=str(ROOT / "data" / "botsuite.db"))
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    app, server = create_server(db_path=args.db, fresh=args.fresh, port=args.port)
    url = f"http://127.0.0.1:{app.port}"
    bots = ", ".join(sorted(app.rt.bots.keys()))
    print("=" * 60)
    print("  统一机器人套件（微信 / Telegram / 飞书）— 仿真模式")
    print(f"  Web 控制台 : {url}")
    print(f"  数据库     : {app.rt.db.path}")
    print(f"  机器人({len(app.rt.bots)}): {bots}")
    print("  按 Ctrl+C 停止")
    print("=" * 60)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")


if __name__ == "__main__":
    main()
