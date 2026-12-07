"""提交前密钥与敏感文件拦截。

在 `git commit` 时由 pre-commit 钩子调用，扫描**暂存区**（不是工作区）——
因为只有暂存区里的内容才会被提交。

为什么要做这件事：
    GitHub 的 Secret scanning 对**公开**仓库免费，改私有后要付费 GHAS。
    私有化等于拆掉一道自动保险，所以在本地补一道。

设计原则：
    1. **宁可漏报也不误报**。误报一次，用户就会用 `git commit --no-verify`
       永久绕过它，防护等于废掉。所以占位符识别必须准。
    2. **规则与执行分离**。本文件是规则，`.git/hooks/pre-commit` 只是调用它，
       这样逻辑能进版本控制，换机器重新装一次就行。
    3. 不引入任何第三方依赖（项目是纯标准库项目）。

用法：
    python scripts/secret_guard.py              # 扫描暂存区（钩子用）
    python scripts/secret_guard.py --all        # 扫描全部已跟踪文件
    python scripts/secret_guard.py --path a b   # 扫描指定文件
    python scripts/secret_guard.py --staged     # 同默认行为

退出码：
    0 = 通过；1 = 发现阻断级问题（提交被拒绝）；2 = 仅警告
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

# --------------------------------------------------------------------------- #
# 规则表
# --------------------------------------------------------------------------- #

# 文件名黑名单：(判断函数, 说明)。命中即**阻断**。
_ENV_SAFE_SUFFIX = (".example", ".sample", ".template", ".dist")


def _is_env_file(name: str) -> bool:
    """判断是否为 env 配置文件。

    要拦的：.env / .env.local / .env.production / prod.env
    要放行的：.env.example / .env.sample / .env.template（只有占位值）
    """
    if name.endswith(_ENV_SAFE_SUFFIX):
        return False
    return name == ".env" or name.startswith(".env.") or name.endswith(".env")


BLOCKED_NAMES = [
    (_is_env_file, ".env 环境配置文件（含真实凭证，只允许提交 .env.example）"),
    (lambda n: n.endswith((".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3")),
     "数据库文件（含真实业务数据）"),
    (lambda n: n.endswith((".key", ".pem", ".p12", ".pfx", ".jks", ".keystore")),
     "证书/私钥文件"),
    (lambda n: n in ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"),
     "SSH 私钥（公钥 .pub 可以提交）"),
    (lambda n: n in ("credentials.json", "service-account.json", ".npmrc", ".pypirc"),
     "可能含令牌的凭证文件"),
]

# 内容规则：(编译后的正则, 说明, 级别)。
# 级别 "block" 会被拒绝提交；"warn" 只提示，不打断。
CONTENT_RULES = [
    (re.compile(r"-----BEGIN\s+(?:RSA\s+|EC\s+|OPENSSH\s+|PGP\s+)?PRIVATE KEY-----"),
     "PEM 私钥内容", "block"),
    (re.compile(r"\bcli_[a-z0-9]{16,}\b"),
     "飞书 App ID（cli_ 开头 16 位以上）", "block"),
    (re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"),
     "Telegram Bot Token（数字:AA... 格式）", "block"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
     "GitHub Token（ghp_/gho_/ghs_ 等）", "block"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
     "OpenAI / Anthropic API Key（sk- 开头）", "block"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
     "AWS Access Key ID", "block"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
     "Google API Key", "block"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
     "Slack Token", "block"),
    # 警告级：长十六进制串可能是密钥，但也可能是哈希/示例，不阻断
    (re.compile(r"\b[0-9a-f]{40,}\b"),
     "长十六进制串（可能是密钥或哈希）", "warn"),
]

# 占位符特征：匹配到的字符串含这些片段即视为示例值放行。
# 这一步是整个脚本最关键的地方——没有它，README 里的 cli_xxxxxxxx 会被误拦，
# 用户就会开始绕过钩子。
#
# 注意：只收「明确表达这是假值」的词。不要收 abcdef / a1b2 / 0000 这类，
# 它们在真实密钥里就是正常出现的十六进制片段——实测 sk-proj-AbCdEf... 
# 曾因含 abcdef 被误放行。
PLACEHOLDER_MARKERS = (
    "example", "sample", "demo", "dummy", "fake", "placeholder",
    "your-", "your_", "change-me", "change_me", "changeme", "replace",
    "todo", "xxxx", "bascnxxxx", "tblxxxx",
)

# 文件名白名单：这些文件跳过内容检查（只查文件名规则）。
# 理由：它们是「用来说明格式」的文档或夹具，且已人工确认不含真值。
SKIP_CONTENT = {
    ".env.example",
    "requirements.txt",
}

# 允许提交的路径前缀（相对仓库根）：测试夹具与示例目录，内容检查降级为警告。
SOFT_PREFIXES = ("tests/", "samples/", "scripts/")

# 二进制或超大文件不做内容扫描
MAX_SCAN_BYTES = 2 * 1024 * 1024


# --------------------------------------------------------------------------- #
# 核心判断
# --------------------------------------------------------------------------- #

def is_placeholder(matched_text: str) -> bool:
    """判断命中的字符串是不是示例值。"""
    low = matched_text.lower()
    return any(m in low for m in PLACEHOLDER_MARKERS)


def _basename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def check_filename(path: str) -> str:
    """检查文件名，返回阻断原因；空串表示通过。"""
    name = _basename(path).lower()
    for judge, reason in BLOCKED_NAMES:
        try:
            if judge(name):
                return reason
        except Exception:  # noqa: BLE001 - 规则本身出错不应炸掉钩子
            continue
    return ""


def _looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def check_content(path: str, data: bytes) -> list[tuple[str, str, str]]:
    """检查文件内容，返回 [(级别, 说明, 脱敏片段), ...]。"""
    name = _basename(path).lower()
    if name in SKIP_CONTENT:
        return []
    if len(data) > MAX_SCAN_BYTES or _looks_binary(data):
        return []

    text = data.decode("utf-8", errors="replace")
    # 测试与示例目录降级为警告，避免夹具误伤
    norm = path.replace("\\", "/")
    soft = any(norm.startswith(p) for p in SOFT_PREFIXES)

    hits: list[tuple[str, str, str]] = []
    for pattern, desc, level in CONTENT_RULES:
        for m in pattern.finditer(text):
            value = m.group(0)
            if is_placeholder(value):
                continue
            # 截取上下文判断是否在注释里声明为示例
            line_start = text.rfind("\n", 0, m.start()) + 1
            line_end = text.find("\n", m.end())
            line = text[line_start: line_end if line_end != -1 else len(text)]
            if is_placeholder(line):
                continue

            if soft and level == "block":
                level = "warn"   # 夹具里的真值只警告
            hits.append((level, desc, _mask(value)))
    return hits


def _mask(value: str) -> str:
    """脱敏显示：只保留前 6 位，避免把密钥原文打到屏幕上/日志里。"""
    v = value.strip()
    return (v[:6] + "…" + f"（{len(v)} 字符）") if len(v) > 8 else v


# --------------------------------------------------------------------------- #
# Git 交互
# --------------------------------------------------------------------------- #

def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, check=False)


def staged_files() -> list[str]:
    """取暂存区里新增/修改的文件（相对仓库根）。"""
    r = _git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z")
    if r.returncode != 0:
        return []
    return [os.fsdecode(p) for p in r.stdout.split(b"\0") if p]


def staged_blob(path: str) -> bytes:
    """读暂存区版本的内容（不是工作区版本）。"""
    r = _git("show", f":{path}")
    return r.stdout if r.returncode == 0 else b""


def tracked_files() -> list[str]:
    r = _git("ls-files", "-z")
    return [os.fsdecode(p) for p in r.stdout.split(b"\0") if p] if r.returncode == 0 else []


# --------------------------------------------------------------------------- #
# 扫描入口
# --------------------------------------------------------------------------- #

def scan(paths: list[str], from_staged: bool) -> tuple[list, list]:
    """扫描给定路径，返回 (阻断列表, 警告列表)。"""
    blocked, warned = [], []
    for path in paths:
        reason = check_filename(path)
        if reason:
            blocked.append((path, reason, ""))
            continue

        data = staged_blob(path) if from_staged else _read_disk(path)
        if data is None:
            continue
        for level, desc, snippet in check_content(path, data):
            item = (path, desc, snippet)
            (blocked if level == "block" else warned).append(item)
    return blocked, warned


def _read_disk(path: str):
    try:
        p = Path(path)
        if p.stat().st_size > MAX_SCAN_BYTES:
            return b""
        return p.read_bytes()
    except OSError:
        return None


def report(blocked, warned) -> int:
    ok, warn_only = "\033[32m", "\033[33m"
    bad, dim, reset = "\033[31m", "\033[2m", "\033[0m"

    if not blocked and not warned:
        return 0

    if blocked:
        print(f"\n{bad}✗ 提交被拒绝：发现 {len(blocked)} 处敏感信息{reset}\n")
        for path, desc, snippet in blocked:
            print(f"  {bad}●{reset} {path}")
            print(f"      {desc}")
            if snippet:
                print(f"      {dim}命中：{snippet}{reset}")
        print(f"\n{dim}如果确认是误报，把该文件加入 .gitignore，"
              f"或修改 scripts/secret_guard.py 的白名单。{reset}")
        print(f"{dim}不要用 git commit --no-verify 绕过——那等于关掉这道防护。{reset}\n")

    if warned:
        print(f"\n{warn_only}⚠ 提示：{len(warned)} 处可疑内容（未阻止提交）{reset}\n")
        for path, desc, snippet in warned:
            print(f"  {warn_only}○{reset} {path} — {desc}")
            if snippet:
                print(f"      {dim}{snippet}{reset}")
        print()

    if blocked:
        return 1
    return 2


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="提交前密钥与敏感文件拦截")
    ap.add_argument("--all", action="store_true", help="扫描全部已跟踪文件")
    ap.add_argument("--path", nargs="+", metavar="FILE", help="扫描指定文件")
    ap.add_argument("--staged", action="store_true", help="扫描暂存区（默认）")
    args = ap.parse_args(argv)

    if args.path:
        blocked, warned = scan(args.path, from_staged=False)
    elif args.all:
        blocked, warned = scan(tracked_files(), from_staged=False)
    else:
        files = staged_files()
        if not files:
            return 0
        blocked, warned = scan(files, from_staged=True)

    return report(blocked, warned)


if __name__ == "__main__":
    sys.exit(main())
