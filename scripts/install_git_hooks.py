"""安装 git 钩子：把密钥拦截挂到 commit 之前。

为什么需要这个脚本：
    `.git/hooks/` 不在版本控制里，clone 下来的仓库没有任何钩子。
    所以「检查逻辑」放 `scripts/secret_guard.py`（进仓库），
    「挂钩子」这一步用本脚本一键完成。

用法：
    python scripts/install_git_hooks.py              # 安装
    python scripts/install_git_hooks.py --uninstall  # 卸载
    python scripts/install_git_hooks.py --force      # 覆盖已有的自定义钩子
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HOOK_NAME = "pre-commit"

# 钩子内容。用 sh 写，Git for Windows 自带 sh。
# 注意这里不写死 python 路径——换机器/换解释器后会失效，
# 改成运行时按 python / python3 / py 顺序探测。
HOOK_TEMPLATE = """#!/bin/sh
# ---------------------------------------------------------------- #
# 自动生成，请勿手改。
# 修改规则到 scripts/secret_guard.py，重装用：
#     python scripts/install_git_hooks.py --force
# ---------------------------------------------------------------- #
# 提交前扫描暂存区：发现密钥、.env、数据库等敏感内容则拒绝提交。

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || exit 0

PY=""
for cand in python python3 py; do
    if command -v "$cand" >/dev/null 2>&1; then
        PY="$cand"
        break
    fi
done

if [ -z "$PY" ]; then
    echo "[secret-guard] 未找到 python，跳过密钥检查（本次提交未受保护）"
    exit 0
fi

export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8

"$PY" "$ROOT/scripts/secret_guard.py" --staged
status=$?

if [ "$status" -eq 1 ]; then
    echo "[secret-guard] 提交已取消。确认是误报再改白名单，不要用 --no-verify 绕过。"
    exit 1
fi

# 退出码 2 是「仅警告」，放行提交
exit 0
"""


def _git_dir() -> Path | None:
    r = subprocess.run(["git", "rev-parse", "--git-dir"], capture_output=True, check=False)
    if r.returncode != 0:
        return None
    return Path(r.stdout.decode("utf-8", errors="replace").strip()).resolve()


def install(force: bool) -> int:
    git_dir = _git_dir()
    if git_dir is None:
        print("✗ 当前目录不是 git 仓库")
        return 1

    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    target = hooks_dir / HOOK_NAME

    if target.exists():
        existing = target.read_text(encoding="utf-8", errors="replace")
        if "secret_guard.py" in existing:
            print(f"✓ 钩子已存在且指向 secret_guard，直接覆盖更新：{target}")
        elif not force:
            print(f"✗ {target} 已存在（看起来是自定义钩子），未覆盖。")
            print("  确认要覆盖请加 --force")
            return 1
        else:
            backup = target.with_suffix(".bak")
            backup.write_text(existing, encoding="utf-8")
            print(f"  原钩子已备份到 {backup}")

    target.write_text(HOOK_TEMPLATE, encoding="utf-8", newline="\n")
    try:
        target.chmod(0o755)   # Windows 上可能无效，Git Bash 仍可执行
    except OSError:
        pass

    print(f"✓ 已安装 {HOOK_NAME} 钩子：{target}")
    print("  下次 git commit 时会自动扫描暂存区。")
    return 0


def uninstall() -> int:
    git_dir = _git_dir()
    if git_dir is None:
        print("✗ 当前目录不是 git 仓库")
        return 1
    target = git_dir / "hooks" / HOOK_NAME
    if not target.exists():
        print("  没有需要卸载的钩子")
        return 0
    if "secret_guard.py" not in target.read_text(encoding="utf-8", errors="replace"):
        print(f"✗ {target} 不是本工具装的，不处理")
        return 1
    target.unlink()
    print("✓ 已卸载 pre-commit 钩子")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="安装/卸载提交前密钥拦截钩子")
    ap.add_argument("--uninstall", action="store_true", help="卸载钩子")
    ap.add_argument("--force", action="store_true", help="覆盖已有的自定义钩子")
    args = ap.parse_args(argv)
    return uninstall() if args.uninstall else install(args.force)


if __name__ == "__main__":
    sys.exit(main())
