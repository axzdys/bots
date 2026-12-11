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
serve_with_restart = _console.serve_with_restart
access_url = _console.access_url
is_exposed = _console.is_exposed


def _check_optional_deps():
    """启动前自检可选依赖，缺了就直说缺什么、怎么装。

    只提示不阻塞：缺 SDK 时飞书通道自动降级，控制台照常可用。
    之所以把「当前解释器路径」打出来，是因为最常见的坑就是
    SDK 装到了另一个 Python 里，换个环境启动就报找不到模块。
    """
    missing = []
    try:
        import lark_oapi  # noqa: F401
    except ImportError:
        missing.append("lark-oapi（飞书真实通道 + 多维表格）")
    if missing:
        print("-" * 60)
        print("  ⚠️  可选依赖缺失，以下功能将自动降级：")
        for m in missing:
            print(f"       · {m}")
        print(f"  当前解释器: {sys.executable}")
        print("  如需真实通道，请在这个解释器下安装：")
        print(f"      \"{sys.executable}\" -m pip install -r requirements.txt")
        print("  不装也不影响本地仿真模式。")
        print("-" * 60)


def main():
    parser = argparse.ArgumentParser(description="统一机器人套件启动器")
    parser.add_argument("--fresh", action="store_true", help="重建数据库并重新灌入演示数据")
    parser.add_argument("--db", default=str(ROOT / "data" / "botsuite.db"))
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    env_file = ROOT / ".env"

    _check_optional_deps()

    def factory(port):
        # 重启时不能带 --fresh，否则会再清一次库；端口沿用当前实际端口
        return create_server(db_path=args.db, fresh=False, port=port, env_file=env_file)

    app, server = create_server(db_path=args.db, fresh=args.fresh, port=args.port, env_file=env_file)
    url = access_url(app)
    bots = ", ".join(sorted(app.rt.bots.keys()))
    print("=" * 60)
    print("  统一机器人套件（微信 / Telegram / 飞书）— 仿真模式")
    print(f"  Web 控制台 : {url}")
    if is_exposed(app):
        print(f"  ⚠ 已监听 {app.host}：控制台没有登录鉴权，请勿直接暴露公网")
    print(f"  数据库     : {app.rt.db.path}")
    print(f"  机器人({len(app.rt.bots)}): {bots}")
    print("  按 Ctrl+C 停止")
    print("=" * 60)
    try:
        serve_with_restart(app, server, factory)
    except KeyboardInterrupt:
        print("\n已停止。")
    except OSError:
        # 点「重启服务」时监听 socket 会被主动关闭，这里属预期流程，不打印堆栈
        pass


if __name__ == "__main__":
    main()
