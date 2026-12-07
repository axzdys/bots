"""Telegram 机器人基类：统一命令解析、命令菜单与内联键盘辅助。

抽基类的原因：10 个 Telegram 机器人有大量共性行为，散着写会各写各的，
迟早漂移。这些共性包括：

1. **命令解析**    Telegram 群聊里命令是 `/status@my_bot` 形式，必须剥掉 @ 后缀；
                   同时 `/cmd` 与中文指令（「订阅」「抓取」）要能同时命中。
2. **命令菜单**    每个机器人声明自己的命令表，由 set_my_commands() 统一导出，
                   真实通道接入时直接调 setMyCommands 即可。
3. **内联键盘**    list / status 这类输出天然适合挂按钮，reply_kb() 统一封装。

设计取向：命令与中文指令并存。Telegram 用户习惯打 /命令，但中文用户群聊里
更自然的是直接说「订阅 xxx」。两种都收，且命令优先。
"""
from core.bus import BaseBot

from .tg_ui import InlineKeyboard, commands_menu, strip_command


class TgBot(BaseBot):
    """Telegram 机器人基类。"""

    platform = "telegram"

    # 命令菜单：[(命令, 描述)]，由 set_my_commands() 导出
    commands: list[tuple[str, str]] = []

    # ---------------------------------------------------------------- 命令解析
    def parse_cmd(self, text: str) -> tuple[str, str]:
        """把输入拆成 (命令, 参数)。

        命令可能是 `/status`、`/status@my_bot`（群聊标准形式）。
        非命令输入返回 ("", 原文)。
        """
        cmd, args = strip_command(text)
        if not cmd:
            return "", (text or "").strip()
        return cmd, args

    def cmd_is(self, text: str, *candidates: str) -> bool:
        """判断输入是否命中给定命令（自动剥离 @botname 后缀）。"""
        cmd, _ = self.parse_cmd(text)
        if not cmd:
            return False
        return cmd in {c.lower() for c in candidates}

    def is_help(self, text: str) -> bool:
        """判断是否是帮助请求。

        用命令解析而不是字符串匹配，否则群聊里的 `/help@my_bot`
        （Telegram 标准形式）会匹配不上。
        """
        cmd, _ = self.parse_cmd(text)
        if cmd in ("/help", "/start", "/h"):
            return True
        return (text or "").strip() in ("帮助", "help", "?", "？")

    def cmd_arg(self, text: str, *candidates: str) -> str | None:
        """若命中命令则返回参数，否则返回 None。

        这是区分「这是 /status 请求」与「这是普通文本」的关键：
        只用 startswith 判断会把「/statusxxx」这类也误判为命令。
        """
        cmd, args = self.parse_cmd(text)
        if not cmd or cmd not in {c.lower() for c in candidates}:
            return None
        return args

    # ---------------------------------------------------------------- 命令菜单
    @classmethod
    def set_my_commands(cls) -> list[dict]:
        """导出 setMyCommands 的 commands 数组（已过滤非法命令名）。"""
        return commands_menu(cls.commands)

    # ---------------------------------------------------------------- 内联键盘
    def reply_kb(self, text, keyboard: InlineKeyboard | None = None,
                 meta: dict | None = None):
        """回复一条带内联键盘的消息。

        text 可以是字符串，也可以是别的机器人方法返回的 Outbound——后者
        直接取它的文本，避免把 Outbound 嵌进文本里导致序列化失败。
        """
        if not isinstance(text, str):
            text = getattr(text, "text", "") or ""
        kb = keyboard if keyboard is not None else InlineKeyboard()
        if not isinstance(kb, InlineKeyboard):
            # 允许直接传已构建好的 dict
            return self.reply_keyboard(text, kb, meta=meta)
        return self.reply_keyboard(text, kb.build(), meta=meta)

    def kb(self) -> InlineKeyboard:
        """新建一个空键盘。"""
        return InlineKeyboard()
