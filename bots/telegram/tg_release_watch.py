"""tg-release-watch：版本发布监控。

订阅 GitHub 仓库，检查是否有新版本。离线环境用确定性的 mock 版本号，
接入真实网络后只需把 `_latest_of` 换成 GitHub Releases API 即可。
"""
import hashlib
from .tg_base import TgBot
from datetime import date



def _latest_of(repo: str) -> str:
    """确定性的「远端最新版本」：同一仓库永远得到同一结果，便于演示与测试。

    接真实通道时替换为 GET /repos/{owner}/{repo}/releases/latest。
    """
    seed = int(hashlib.md5(repo.lower().encode("utf-8")).hexdigest()[:6], 16)
    return f"{1 + seed % 3}.{seed % 10}.{seed % 7}"


def _parse(v: str) -> tuple[int, int, int]:
    try:
        a, b, c = (v or "0.0.0").split(".")
        return int(a), int(b), int(c)
    except (ValueError, AttributeError):
        return 0, 0, 0


class TgReleaseWatch(TgBot):
    bot_id = "tg-release-watch"
    name = "版本发布监控"
    description = "订阅仓库版本更新，检查是否有新 release"
    help_text = (
        "📦 版本监控：\n"
        "· 监控 add sqlite/sqlite      订阅仓库（owner/repo）\n"
        "· 监控 rm sqlite/sqlite       取消订阅\n"
        "· 监控列表                    已订阅仓库与当前版本\n"
        "· 检查更新                    对比远端版本，列出有更新的\n"
        "离线模式使用确定性的模拟版本号，接真实通道时替换数据源即可。"
    )
    commands = [
        ("watch", "订阅仓库版本监控"),
        ("unwatch", "取消监控"),
        ("list", "监控列表"),
        ("check", "检查是否有新版本"),
    ]

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/list")
        if arg is not None or text.startswith("监控列表"):
            return [self._list_reply()]
        arg = self.cmd_arg(text, "/check")
        if arg is not None or text.startswith("检查更新"):
            return [self._check_reply()]
        arg = self.cmd_arg(text, "/watch")
        if arg is not None:
            return [self._manage(arg)]
        if text.startswith("监控"):
            return [self._manage(text[2:].strip())]
        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📋 监控列表", {"action": "list"})
        kb.row("🔄 检查更新", {"action": "check"}, style="primary")
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _list_reply(self):
        """监控列表：每个仓库挂「检查更新 / 取消监控」。"""
        rows = self._repos()
        if not rows:
            kb = self.kb()
            kb.row("🔄 检查更新", {"action": "check"})
            return self.reply_kb("还没有监控的仓库。用「监控 add owner/repo」添加。", kb)
        lines = ["📋 监控列表："]
        kb = self.kb()
        for r in rows:
            d = r["data"]
            lines.append(f"  #{r['id']} {d.get('repo')}（当前 {d.get('current')}）")
            kb.row(f"🔄 检查 #{r['id']}", {"action": "check_one", "id": str(r["id"])},
                   f"🗑️ 取消 #{r['id']}", {"action": "unwatch", "id": str(r["id"])})
        kb.row("🔄 全部检查", {"action": "check"}, style="primary")
        return self.reply_kb("\n".join(lines), kb)

    def _check_reply(self):
        kb = self.kb()
        kb.row("📋 监控列表", {"action": "list"})
        return self.reply_kb(self._check(), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "list":
            return [self._list_reply()]
        if action == "check":
            return [self._check_reply()]
        if action == "check_one":
            rid = args[0] if args else ""
            rows = [r for r in self._repos() if str(r["id"]) == rid]
            if not rows:
                return [self.reply_text("监控不存在。")]
            result = self._check_one(rows[0])
            kb = self.kb()
            kb.row("📋 监控列表", {"action": "list"})
            return self.reply_kb(result, kb)
        if action == "unwatch":
            rid = args[0] if args else ""
            for r in self._repos():
                if str(r["id"]) == rid:
                    self.db.delete_record(r["id"])
                    return [self._list_reply()]
            return [self.reply_text("监控不存在。")]
        return [self.reply_text("未知操作。")]

    def _repos(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "repo", limit=200)

    def _manage(self, arg: str):
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：监控 add sqlite/sqlite")
        action = parts[0].lower()
        target = parts[1].strip() if len(parts) > 1 else ""
        if action in ("add", "加", "订阅"):
            if "/" not in target:
                return self.reply_text("仓库要写成 owner/repo，例如 sqlite/sqlite")
            if any(r["data"].get("repo", "").lower() == target.lower() for r in self._repos()):
                return self.reply_text(f"「{target}」已经在监控里了。")
            self.db.add_record(self.bot_id, "repo", {
                "repo": target, "current": "0.0.0", "latest_seen": None,
                "added": date.today().isoformat(), "checked": None,
            })
            kb = self.kb()
            kb.row("🔄 检查更新", {"action": "check"}, style="primary")
            kb.row("📋 监控列表", {"action": "list"})
            return self.reply_kb(f"📦 已订阅仓库「{target}」，点「检查更新」看是否有新版本。", kb)
        if action in ("rm", "删", "取消", "退订"):
            hit = [r for r in self._repos() if r["data"].get("repo", "").lower() == target.lower()]
            if not hit:
                return self.reply_text(f"没有监控「{target}」。")
            self.db.delete_record(hit[0]["id"])
            return self.reply_text(f"🗑 已取消监控「{target}」")
        return self.reply_text("用法：监控 add owner/repo ｜ 监控 rm owner/repo ｜ 监控列表")

    def _list(self) -> str:
        rows = self._repos()
        if not rows:
            return "还没有监控任何仓库。发「监控 add sqlite/sqlite」开始。"
        lines = [f"📦 监控中（{len(rows)}）："]
        for r in rows:
            d = r["data"]
            cur = d.get("current") or "-"
            checked = d.get("checked") or "未检查"
            lines.append(f"  · {d['repo']:<32} 当前 {cur:<8} 上次检查 {checked}")
        return "\n".join(lines)

    def _check_one(self, row: dict) -> str:
        """检查单个仓库是否有新版本，返回结果文本。"""
        today = date.today().isoformat()
        d = row["data"]
        repo = d["repo"]
        cur = d.get("current") or "0.0.0"
        latest = _latest_of(repo)
        self.db.update_record(row["id"], {"latest_seen": latest, "checked": today})
        if _parse(latest) > _parse(cur):
            self.db.update_record(row["id"], {"current": latest})
            return f"🔔 {repo}：{cur} → {latest}（有更新）"
        return f"✅ {repo}：{cur}（无更新）"

    def _check(self) -> str:
        rows = self._repos()
        if not rows:
            return "还没有监控任何仓库。"
        today = date.today().isoformat()
        updates, same = [], 0
        for r in rows:
            d = r["data"]
            repo = d["repo"]
            cur = d.get("current") or "0.0.0"
            latest = _latest_of(repo)
            self.db.update_record(r["id"], {"latest_seen": latest, "checked": today})
            if _parse(latest) > _parse(cur):
                self.db.update_record(r["id"], {"current": latest})
                updates.append((repo, cur, latest))
            else:
                same += 1
        if not updates:
            return f"📦 检查了 {len(rows)} 个仓库，都是最新的（{same} 个无更新）。"
        lines = [f"📦 发现 {len(updates)} 个仓库有新版本："]
        for repo, old, new in updates:
            lines.append(f"  🔔 {repo}：{old} → {new}")
        if same:
            lines.append(f"（另有 {same} 个无更新）")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "tg_release_daily", "desc": "每天 10:00 检查仓库版本更新"}]

    def scheduled(self, now=None) -> list:
        if not self._repos():
            return []
        text = self._check()
        if "都是最新的" in text:
            return []
        return [self.reply_text(text)]
