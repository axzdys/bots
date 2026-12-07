"""tg-infra-watch：主机/脚本/服务静默心跳接收与告警推送，支持 /status 与告警静默。"""
import time

from core.bus import Outbound
from core.config import env_int
from core.utils import now_iso
from .tg_base import TgBot

LEVELS = ("info", "warn", "critical")


class TgInfraWatch(TgBot):
    bot_id = "tg-infra-watch"
    name = "基础设施哨兵"
    description = "心跳接收、告警推送、静默管理、状态巡检"
    handles_ = ("/status", "状态", "心跳", "告警", "静默")
    commands = [
        ("status", "主机状态巡检"),
        ("heartbeat", "上报一次心跳"),
        ("alert", "推送一条告警"),
        ("silence", "静默某台主机的告警"),
        ("help", "查看指令说明"),
    ]
    help_text = (
        "🛰️ 基础设施哨兵：\n"
        "· 心跳 <host>                上报心跳（脚本 cron 调用）\n"
        "· 告警 <host> <内容> [级别]  推送告警（info/warn/critical）\n"
        "· 静默 <host> [分钟]         静默该主机告警（默认 60 分钟）\n"
        "· /status                    主机状态巡检（心跳超龄检测）"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None):
        super().__init__(db, bus, cfg)
        self.stale_min = int(self.cfg.get("stale_min", env_int("INFRA_STALE_HEARTBEAT_MIN", 15)))
        self.silence_default_min = int(self.cfg.get("silence_default_min", env_int("INFRA_ALERT_SILENCE_DEFAULT_MIN", 60)))

    # ------------------------------------------------------------ 工具
    def _silence_key(self, host: str) -> str:
        return f"infra_silence:{host}"

    def is_silenced(self, host: str) -> bool:
        until = self.db.get_kv(self._silence_key(host))
        if not until:
            return False
        try:
            return float(until) > time.time()
        except ValueError:
            return False

    def silence(self, host: str, minutes: int) -> None:
        self.db.set_kv(self._silence_key(host), str(time.time() + minutes * 60))

    def _hosts(self) -> list[str]:
        rows = self.db.find_records(bot=self.bot_id, type="heartbeat", limit=500)
        seen = []
        for r in rows:
            h = r["data"].get("host")
            if h and h not in seen:
                seen.append(h)
        return seen

    def _last_heartbeat(self, host: str) -> dict | None:
        rows = self.db.find_records(bot=self.bot_id, type="heartbeat", limit=500)
        for r in rows:
            if r["data"].get("host") == host:
                return r
        return None

    # ------------------------------------------------------------ 指令
    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()

        arg = self.cmd_arg(text, "/status")
        if arg is not None or text.startswith("状态"):
            return [self._status_reply()]

        arg = self.cmd_arg(text, "/heartbeat")
        if arg is not None:
            return [self._heartbeat(arg, msg)]
        if text.startswith("心跳"):
            return [self._heartbeat(text[2:].strip(), msg)]

        arg = self.cmd_arg(text, "/alert")
        if arg is not None:
            return [self._alert(arg, msg)]
        if text.startswith("告警"):
            return [self._alert(text[2:].strip(), msg)]

        arg = self.cmd_arg(text, "/silence")
        if arg is not None:
            return [self._silence_cmd(arg)]
        if text.startswith("静默"):
            return [self._silence_cmd(text[2:].strip())]

        if self.is_help(text):
            return [self._help_reply()]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 带键盘的回复
    def _help_reply(self):
        cmds = self.set_my_commands()
        menu = "  ".join(f"/{c['command']}" for c in cmds) if cmds else "（无）"
        kb = self.kb()
        kb.row("🛰️ 状态巡检", {"action": "status"}, style="primary")
        return self.reply_kb(f"{self.help_text}\n\n命令菜单：{menu}", kb)

    def _status_reply(self):
        """状态巡检：每台主机挂「静默 1 小时」按钮，失联主机一键处理。"""
        hosts = self._hosts()
        if not hosts:
            kb = self.kb()
            kb.row("💓 上报心跳", {"action": "heartbeat"})
            return self.reply_kb("暂无心跳数据。", kb)
        kb = self.kb()
        for h in hosts:
            kb.row(f"🔇 静默 {h}", {"action": "silence", "host": h})
        kb.row("🛰️ 刷新状态", {"action": "status"}, style="primary")
        return self.reply_kb(self.status_view(), kb)

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户"):
        action = cb.get("action") or ""
        args = cb.get("args") or []
        if action == "status":
            return [self._status_reply()]
        if action == "silence":
            host = args[0] if args else ""
            if not host:
                return [self.reply_text("用法：静默 <host> [分钟]")]
            self.silence(host, self.silence_default_min)
            kb = self.kb()
            kb.row("🛰️ 状态巡检", {"action": "status"})
            return self.reply_kb(f"🔇 已静默 {host} {self.silence_default_min} 分钟（期间告警只记录不推送）。", kb)
        if action == "heartbeat":
            return [self.reply_text("请发送：心跳 <host>")]
        return [self.reply_text("未知操作。")]

    def _heartbeat(self, host: str, msg) -> Outbound:
        if not host:
            return self.reply_text("用法：心跳 <host>")
        self.db.add_record(self.bot_id, "heartbeat", {"host": host, "source": msg.user_name, "note": "manual"})
        return self.reply_text(f"💓 已记录 {host} 心跳。")

    def _alert(self, body: str, msg):
        parts = body.split()
        if not parts:
            return self.reply_text("用法：告警 <host> <内容> [info|warn|critical]")
        host = parts[0]
        level = "warn"
        content = " ".join(parts[1:])
        for lv in LEVELS:
            if parts[-1].lower() == lv:
                level = lv
                content = " ".join(parts[1:-1]) or "（无内容）"
                break
        if self.is_silenced(host):
            self.db.add_record(self.bot_id, "alert", {"host": host, "level": level, "content": content, "silenced": True})
            return self.reply_text(f"🔇 {host} 处于静默期，告警已记录但未推送。")
        self.db.add_record(self.bot_id, "alert", {"host": host, "level": level, "content": content, "silenced": False})
        icon = {"info": "ℹ️", "warn": "⚠️", "critical": "🚨"}[level]
        return self.reply_text(f"{icon} [告警·{level}] 主机 {host}：{content}\n（{now_iso()}）")

    def _silence_cmd(self, arg: str) -> Outbound:
        parts = arg.split()
        if not parts:
            return self.reply_text("用法：静默 <host> [分钟]")
        host = parts[0]
        minutes = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else self.silence_default_min
        self.silence(host, minutes)
        return self.reply_text(f"🔇 已静默 {host} {minutes} 分钟（期间告警只记录不推送）。")

    # ------------------------------------------------------------ 巡检
    def status_view(self) -> str:
        hosts = self._hosts()
        if not hosts:
            return "暂无心跳数据。"
        lines = ["🛰️ 主机状态巡检："]
        now_ts = time.time()
        for h in hosts:
            hb = self._last_heartbeat(h)
            ts = self._parse_iso_ts(hb["created_at"]) if hb else 0
            age_min = (now_ts - ts) / 60 if ts else None
            stale = age_min is None or age_min > self.stale_min
            sil = "🔇静默中" if self.is_silenced(h) else ""
            if age_min is None:
                age_str = "无心跳"
            elif age_min < 1:
                age_str = "刚刚"
            else:
                age_str = f"{age_min:.0f} 分钟前"
            flag = "🔴 心跳超龄" if stale else "🟢 心跳正常"
            alerts = [r for r in self.db.find_records(bot=self.bot_id, type="alert", limit=100) if r["data"].get("host") == h]
            lines.append(f"  {h}: {flag}（最后心跳 {age_str}）告警 {len(alerts)} 条 {sil}".rstrip())
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "infra_stale_check", "desc": f"心跳超龄巡检（>{self.stale_min} 分钟视为失联）"}]

    def scheduled(self, now=None) -> list[Outbound]:
        """定时巡检：超龄主机生成失联告警（未静默才推送，每主机去重直到新心跳）。"""
        outs = []
        now_ts = time.time()
        for h in self._hosts():
            hb = self._last_heartbeat(h)
            ts = self._parse_iso_ts(hb["created_at"]) if hb else 0
            if ts and (now_ts - ts) / 60 <= self.stale_min:
                self.db.set_kv(f"infra_stale_alerted:{h}", "0")
                continue
            if self.db.get_kv(f"infra_stale_alerted:{h}", "0") == "1":
                continue  # 已告警过，避免重复推送
            self.db.set_kv(f"infra_stale_alerted:{h}", "1")
            self.db.add_record(self.bot_id, "alert", {"host": h, "level": "critical", "content": "心跳超龄失联", "silenced": False})
            if self.is_silenced(h):
                continue
            outs.append(self.reply_text(f"🚨 [巡检] 主机 {h} 心跳超龄（>{self.stale_min} 分钟），疑似失联！"))
        if not outs:
            outs.append(self.reply_text("✅ 巡检完成：全部主机心跳正常。"))
        return outs

    @staticmethod
    def _parse_iso_ts(iso: str) -> float:
        from datetime import datetime

        try:
            return datetime.fromisoformat(iso).timestamp()
        except ValueError:
            return 0.0
