"""tg-restricted-relay：受限频道与导出包批量转发器。

能力：
1. 聊天记录导出包解析与筛选（媒体类型 / 消息 ID 范围 / 日期 / 关键词），
   入队前输出数量统计与缺失文件预览；
2. 外部下载器桥接（命令模板占位符 {url} {out_dir}）与本地媒体目录批量入队；
3. 断点续传队列（SQLite 持久化状态机）、单条间隔限流、FLOOD_WAIT/429
   自动退避、失败重试，支持 /status /pause /resume /retry_failed 控制指令。
"""
from core.config import env_float, env_str
from core.queue import RelayQueue
from .download_bridge import DownloadBridge
from .export_parser import ExportPackage, apply_filter, filter_from_expr, to_queue_items
from .tg_base import TgBot
from .tg_ui import split_message

DEFAULT_EXPORT_DIR = "samples/export_package"

HELP = """🚚 受限频道转发器指令：
· 预览 [筛选]         解析导出包并预览统计（含缺失文件清单）
· 入队 [筛选]         按筛选入队转发任务
· /status             转发队列状态
· 处理 [N]            处理一批任务（默认 10）
· /pause | /resume    暂停 / 恢复队列
· /retry_failed       重试全部失败任务
· 断点恢复            中断后恢复队列（processing→pending）
· 本地入队 <目录>     扫描本地媒体目录批量入队
· 下载 <url>          经外部下载器桥接下载（沙盒默认 dry-run）
筛选表达式：type=photo,video id=100-200 from=2025-09-01 to=2025-10-31 kw=教程"""


def make_simulated_sender(db):
    """仿真发送通道：可注入模拟失败/限流（通过 kv 控制，便于演示）。"""
    counter = {"n": 0}

    def send(job: dict) -> None:
        counter["n"] += 1
        fail_rate = int(db.get_kv("relay_sim_fail_rate", "0") or 0)
        flood_rate = int(db.get_kv("relay_sim_flood_rate", "0") or 0)
        # 确定性伪随机：按计数器取模命中
        if flood_rate > 0 and counter["n"] % max(100 // max(flood_rate, 1), 1) == 0:
            from core.queue import FloodWait

            raise FloodWait(0)
        if fail_rate > 0 and counter["n"] % max(100 // max(fail_rate, 1), 1) == 0:
            raise RuntimeError("模拟网络错误")

    return send


class TgRestrictedRelay(TgBot):
    bot_id = "tg-restricted-relay"
    name = "受限频道转发器"
    description = "导出包解析筛选、下载器桥接、断点续传批量转发"
    help_text = HELP
    # 自己认的触发词（路由层据此判断聚合时该模块能否参与）
    handles_ = ("/status", "队列状态", "暂停", "恢复", "重试失败", "断点恢复",
                "处理", "预览", "入队", "本地入队", "下载", "清空队列")
    commands = [
        ("status", "转发队列状态"),
        ("preview", "预览导出包内容"),
        ("enqueue", "按筛选条件入队"),
        ("run", "处理一批转发任务"),
        ("pause", "暂停转发队列"),
        ("resume", "恢复转发队列"),
        ("retry_failed", "重试全部失败任务"),
        ("recover", "断点恢复中断任务"),
        ("clear", "清空队列"),
    ]

    def __init__(self, db, bus=None, cfg: dict | None = None):
        super().__init__(db, bus, cfg)
        cfg = cfg or {}
        self.export_dir = cfg.get("export_dir") or env_str("SAMPLE_EXPORT_DIR", DEFAULT_EXPORT_DIR)
        self.sender = cfg.get("sender") or make_simulated_sender(db)
        self.queue = RelayQueue(
            db,
            sender=self.sender,
            interval_sec=cfg.get("interval_sec", env_float("TG_FORWARD_INTERVAL_SEC", 2.0)),
            max_retries=cfg.get("max_retries", int(env_float("TG_FORWARD_MAX_RETRIES", 3))),
            backoff_base=cfg.get("backoff_base", env_float("TG_FORWARD_BACKOFF_BASE_SEC", 30.0)),
        )
        self.bridge = DownloadBridge(
            cmd_template=cfg.get("download_cmd") or env_str("TG_DOWNLOAD_CMD", ""),
            out_dir=cfg.get("download_out_dir") or env_str("TG_DOWNLOAD_OUT_DIR", "./downloads"),
            timeout_sec=cfg.get("download_timeout", int(env_float("TG_DOWNLOAD_TIMEOUT_SEC", 1800))),
            allow_exec=cfg.get("allow_exec", False),
        )

    # ------------------------------------------------------------ 指令入口
    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        # 命令优先：/status 与 /status@my_bot 都要命中（群聊标准形式）
        arg = self.cmd_arg(text, "/status")
        if arg is not None or text.startswith("队列状态"):
            return [self._status_reply()]

        if self.cmd_is(text, "/pause") or text.startswith("暂停"):
            self.queue.pause()
            return [self.reply_text("⏸️ 队列已暂停（断点已持久化）。使用 /resume 恢复。")]

        if self.cmd_is(text, "/resume") or text.startswith("恢复"):
            self.queue.resume()
            return [self.reply_text("▶️ 队列已恢复。")]

        if self.cmd_is(text, "/retry_failed") or text.startswith("重试失败"):
            n = self.queue.retry_failed()
            return [self.reply_text(f"♻️ 已把 {n} 条失败任务重新入队。")]

        if self.cmd_is(text, "/recover") or text.startswith("断点恢复"):
            n = self.queue.recover()
            return [self.reply_text(f"🧩 已复位 {n} 条中断任务（processing→pending），继续断点续传。")]

        arg = self.cmd_arg(text, "/run")
        if arg is not None:
            return [self._batch_reply(self._parse_int(arg, default=10))]
        if text.startswith("处理"):
            return [self._batch_reply(self._parse_int(text, default=10))]

        arg = self.cmd_arg(text, "/preview")
        if arg is not None:
            return [self.reply_text(self._cmd_preview(expr=arg))]
        if text.startswith("预览"):
            return [self.reply_text(self._cmd_preview(expr=text[2:].strip()))]

        arg = self.cmd_arg(text, "/enqueue")
        if arg is not None:
            return [self._cmd_enqueue(expr=arg)]
        if text.startswith("入队"):
            return [self._cmd_enqueue(expr=text[2:].strip())]

        if self.cmd_is(text, "/clear") or text.startswith("清空队列"):
            n = self.queue.clear()
            return [self.reply_text(f"🗑️ 已清空 {n} 条队列任务。")]

        if text.startswith("本地入队"):
            return [self.reply_text(self._cmd_local_enqueue(text[4:].strip()))]
        if text.startswith("下载"):
            return [self.reply_text(self._cmd_download(text[2:].strip()))]

        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。发送「帮助」查看指令列表。\n\n" + self._fmt_status())]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        """帮助 + 命令菜单（对应 Telegram 的 setMyCommands 列表）。"""
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("📊 队列状态", {"action": "status"})
        kb.row("📦 预览导出包", {"action": "preview"})
        kb.row("➡️ 全部入队", {"action": "enqueue"})
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _status_reply(self):
        """队列状态：Telegram 上最典型的「看状态 + 一键操作」场景。"""
        s = self.queue.stats()
        kb = self.kb()
        if s["paused"]:
            kb.row("▶️ 恢复", {"action": "resume"}, style="success")
        else:
            kb.row("▶️ 处理一批", {"action": "run", "n": "10"}, style="primary")
            kb.row("⏸️ 暂停", {"action": "pause"})
        if s["failed"]:
            kb.row("♻️ 重试失败", {"action": "retry_failed"}, style="danger")
        kb.row("🧩 断点恢复", {"action": "recover"})
        return self.reply_kb(self._fmt_status(), kb)

    def _batch_reply(self, n: int):
        summary = self.queue.run_batch(max_n=n)
        kb = self.kb()
        kb.row("📊 查看状态", {"action": "status"})
        if summary.get("failed"):
            kb.row("♻️ 重试失败", {"action": "retry_failed"}, style="danger")
        return self.reply_kb(self._fmt_batch(summary), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        """内联键盘回调：把 callback_data 转成对应操作。"""
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "status":
            return [self._status_reply()]
        if action == "preview":
            return [self.reply_text(self._cmd_preview(expr=""))]
        if action == "enqueue":
            return [self._cmd_enqueue(expr="")]
        if action == "run":
            n = self._parse_int(args[0] if args else "", default=10)
            return [self._batch_reply(n)]
        if action == "pause":
            self.queue.pause()
            return [self.reply_text("⏸️ 队列已暂停。")]
        if action == "resume":
            self.queue.resume()
            return [self.reply_text("▶️ 队列已恢复。")]
        if action == "retry_failed":
            n = self.queue.retry_failed()
            return [self.reply_text(f"♻️ 已把 {n} 条失败任务重新入队。")]
        if action == "recover":
            n = self.queue.recover()
            return [self.reply_text(f"🧩 已复位 {n} 条中断任务。")]
        return [self.reply_text("未知操作。")]

    # ------------------------------------------------------------ 子命令
    def _cmd_preview(self, expr: str) -> str:
        try:
            pkg = ExportPackage(self.export_dir)
            msgs = pkg.parse()
        except FileNotFoundError as e:
            return f"❌ {e}"
        f = filter_from_expr(expr)
        selected, stats = apply_filter(msgs, f)
        lines = [
            f"📦 导出包《{pkg.meta()['name']}》解析完成：共 {stats['parsed']} 条消息",
            f"🔍 筛选命中：{stats['selected']} 条  类型分布：{self._fmt_types(stats['by_type'])}",
        ]
        if stats["missing_count"]:
            lines.append(f"⚠️ 缺失媒体文件 {stats['missing_count']} 个（发送时将自动跳过）：")
            lines += [f"   · {p}" for p in stats["missing_files"]]
        else:
            lines.append("✅ 无缺失媒体文件")
        if stats["preview"]:
            lines.append("—— 前几条预览 ——")
            for p in stats["preview"]:
                from core.utils import truncate

                lines.append(f"  #{p['msg_id']} [{p['media_type']}] {p['date']} {truncate(p['text'], 40)}")
        lines.append("发送「入队 " + expr + "」开始转发任务。")
        return "\n".join(lines)

    def _cmd_enqueue(self, expr: str):
        try:
            pkg = ExportPackage(self.export_dir)
            msgs = pkg.parse()
        except FileNotFoundError as e:
            return self.reply_text(f"❌ {e}")
        f = filter_from_expr(expr)
        selected, stats = apply_filter(msgs, f)
        if not selected:
            return self.reply_text("筛选结果为空，未入队。请调整筛选表达式。")
        items = to_queue_items(selected, source=str(pkg.root))
        ids = self.queue.enqueue(items)
        lines = [
            f"✅ 已入队 {len(ids)} 条转发任务（source=导出包）",
            f"   类型分布：{self._fmt_types(stats['by_type'])}",
        ]
        if stats["missing_count"]:
            lines.append(f"⚠️ 其中 {stats['missing_count']} 条媒体文件缺失，发送时将标记 skipped")
        lines.append("发送「处理 10」开始模拟发送。")
        kb = self.kb()
        kb.row("▶️ 立即处理一批", {"action": "run", "n": "10"}, style="primary")
        kb.row("📊 查看状态", {"action": "status"})
        return self.reply_kb("\n".join(lines), kb)

    def _cmd_local_enqueue(self, directory: str) -> str:
        if not directory:
            return "用法：本地入队 <目录路径>"
        try:
            result = self.bridge.enqueue_local_dir(self.queue, directory)
        except FileNotFoundError as e:
            return f"❌ {e}"
        if not result["enqueued"]:
            return f"目录 {directory} 未发现可入队媒体文件。"
        return f"✅ 扫描到 {result['found']} 个媒体文件，已全部入队（source=local_dir）。"

    def _cmd_download(self, url: str) -> str:
        if not url:
            return "用法：下载 <url>"
        result = self.bridge.run(url)
        if not result.get("ok"):
            return f"❌ 下载桥接失败：{result.get('error')}"
        lines = ["⬇️ 下载器桥接", f"   命令：{result['command']}", f"   输出目录：{result['out_dir']}"]
        if result.get("executed"):
            lines.append("✅ 已真实执行")
            if result.get("returncode") == 0:
                lines.append("可用「本地入队」把产物媒体批量入队转发。")
        else:
            lines.append("(dry-run：沙盒模式未真实执行，配置 TG_DOWNLOAD_CMD 并允许执行后生效)")
        return "\n".join(lines)

    # ------------------------------------------------------------ 展示
    def _fmt_status(self) -> str:
        s = self.queue.stats()
        return (
            f"📊 转发队列状态：{'⏸️ 已暂停' if s['paused'] else '▶️ 运行中'}\n"
            f"  待发送 pending：{s['pending']}\n  发送中 processing：{s['processing']}\n"
            f"  ✅ 完成 done：{s['done']}\n  ❌ 失败 failed：{s['failed']}\n"
            f"  ⏭️ 跳过 skipped：{s['skipped']}\n  合计：{s['total']}"
        )

    def _fmt_batch(self, summary: dict) -> str:
        if summary.get("paused"):
            return "⏸️ 队列处于暂停状态，先 /resume。"
        return (
            f"本批处理 {summary['processed']} 条：\n"
            f"  ✅ 发送成功 {summary['sent']}｜♻️ 退避重试 {summary['retried']}"
            f"（限流 {summary['flood_waits']}）｜❌ 终态失败 {summary['failed']}｜⏭️ 跳过 {summary['skipped']}\n"
            + self._fmt_status()
        )

    @staticmethod
    def _fmt_types(by_type: dict) -> str:
        if not by_type:
            return "-"
        return " ".join(f"{k}×{v}" for k, v in sorted(by_type.items(), key=lambda x: -x[1]))

    @staticmethod
    def _parse_int(text: str, default: int) -> int:
        import re

        m = re.search(r"(\d+)", text)
        return int(m.group(1)) if m else default
