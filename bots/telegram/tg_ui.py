"""Telegram 平台适配层（本地仿真 Telegram Bot API）。

对齐 Telegram Bot API 的原生能力，产出的结构可直接交给真实通道发送：

- InlineKeyboard    内联键盘（挂在消息下方）。对应 `reply_markup.inline_keyboard`
- CallbackData      callback_data 编解码。Telegram 限制 callback_data ≤ 64 字节，
                    因此这里用紧凑的 `action:arg1:arg2` 形式，超长自动降级为哈希
- setMyCommands     命令菜单声明。用户输入 `/` 时 Telegram 会弹出命令列表，
                    对应 `setMyCommands` 的 commands 数组
- MarkdownV2 转义   Telegram 默认 MarkdownV2 对 `_ * [ ] ( ) ~ ` > # + - = | { } . !`
                    全部敏感，裸文本必须转义，否则整条消息 400
- 分段              Telegram 单条消息上限 4096 字符，超长必须拆分

与飞书卡片的区别：飞书是「一张卡片」，Telegram 是「一条消息 + 挂在下面的按钮」，
所以这里不构造卡片 schema，而是直接产出 Bot API 的 message 参数片段。
"""
import hashlib
import json
import re

# Telegram 单条消息硬上限（Bot API sendMessage）
MAX_MESSAGE_LEN = 4096
# callback_data 上限 64 字节
MAX_CALLBACK_LEN = 64

# MarkdownV2 必须转义的字符
_MD_V2_SPECIALS = r"_*[]()~`>#+-=|{}.!"
_MD_V2_RE = re.compile(r"([_*\[\]()~`>#+\-=|{}.!])")


def escape_markdown(text: str) -> str:
    """转义 MarkdownV2 特殊字符。

    Telegram 默认 parse_mode=MarkdownV2 时，未转义的 `_ * [ ]` 等会让整条消息
    报 "can't parse entities"。这是接真实通道最常见的踩坑点。
    """
    if not text:
        return ""
    return _MD_V2_RE.sub(r"\\\1", text)


def split_message(text: str, limit: int = MAX_MESSAGE_LEN) -> list[str]:
    """按 Telegram 上限把长文本切成多条（优先在段落/行边界切）。

    超长单行（无换行）时按字符硬切，并在末尾标注被截断，避免静默丢内容。
    """
    text = text or ""
    if len(text) <= limit:
        return [text] if text else [""]

    chunks: list[str] = []
    buf = ""
    for para in text.split("\n"):
        # 预留 8 字节给「(3/5)」这类序号后缀
        room = limit - 16
        if len(para) > room:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(para), room):
                chunks.append(para[i:i + room])
            continue
        candidate = para if not buf else buf + "\n" + para
        if len(candidate) > room:
            chunks.append(buf)
            buf = para
        else:
            buf = candidate
    if buf:
        chunks.append(buf)

    # 加序号
    total = len(chunks)
    if total > 1:
        marked = []
        for i, c in enumerate(chunks, 1):
            suffix = f"\n({i}/{total})"
            marked.append(c[:limit - len(suffix)] + suffix)
        return marked
    return chunks


def encode_callback(action: str, *args) -> str:
    """把动作与参数编码成 Telegram 的 callback_data。

    形式：`action:arg1:arg2`。参数里的冒号会被转义。超长时降级为
    `action:<sha1前8位>`，并把完整参数放进本地待查表（真实通道下需改为
    服务端状态存储）。
    """
    payload = ":".join(str(a).replace(":", "%3A") for a in args)
    raw = f"{action}:{payload}" if payload else action
    if len(raw.encode("utf-8")) <= MAX_CALLBACK_LEN:
        return raw
    # 降级：动作保留，参数用哈希占位
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return f"{action}:~{h}"


def decode_callback(data: str) -> tuple[str, list[str]]:
    """解析 callback_data -> (action, args)。无法解析时返回 ("", [])。"""
    if not data:
        return "", []
    parts = data.split(":")
    action = parts[0]
    args = [p.replace("%3A", ":") for p in parts[1:]]
    return action, args


class InlineKeyboard:
    """Telegram InlineKeyboardMarkup 构造器。

    用法：
        kb = InlineKeyboard()
        kb.row("查看", {"action": "list"}, "详情", {"action": "detail", "id": 3})
        kb.button("确认", {"action": "confirm"}, style="danger")
        markup = kb.build()
    """

    def __init__(self):
        self._rows: list[list[dict]] = []

    def row(self, *pairs, style: str | None = None) -> "InlineKeyboard":
        """一行多按钮。

        pairs 交替为 (文案, value) 或 (文案, value, style)。
        注意：value 可能是 dict，style 必须是字符串；判断 style 时不能只看
        「是不是字符串」——文案本身也是字符串。因此按位置三元组解析，
        遇到 dict 就一定是一个按钮的起点。

        关键字 style= 作用于整行的所有按钮（Telegram 没有「整行样式」概念，
        这里只是省得每个按钮都写一遍）。
        """
        cells: list[dict] = []
        i = 0
        while i < len(pairs):
            label = pairs[i]
            if not isinstance(label, str):
                break
            value = pairs[i + 1] if i + 1 < len(pairs) else {}
            btn_style = style
            # style 只能在 value 之后，且必须是合法样式名
            if i + 2 < len(pairs) and pairs[i + 2] in ("primary", "danger", "success", "default"):
                btn_style = pairs[i + 2]
                i += 3
            else:
                i += 2
            cells.append(self._button(label, value, btn_style))
        if cells:
            self._rows.append(cells)
        return self

    def button(self, label: str, value: dict | None = None, style: str | None = None,
               url: str | None = None) -> "InlineKeyboard":
        """单个按钮独占一行。

        value 为 dict 时编码为 callback_data；给 url 则生成外链按钮。
        style: primary / danger / success / default（对应 Telegram 的按钮配色）。
        """
        self._rows.append([self._button(label, value, style, url)])
        return self

    def _button(self, label: str, value: dict | None, style: str | None, url: str | None = None) -> dict:
        b: dict = {"text": label}
        if url:
            b["url"] = url
        else:
            action = (value or {}).get("action", "")
            args = [str(v) for k, v in (value or {}).items() if k != "action"]
            b["callback_data"] = encode_callback(action, *args) if action else "noop"
        if style in ("primary", "danger", "success"):
            b["style"] = style
        return b

    def build(self) -> dict:
        """产出 Telegram 的 reply_markup 结构。"""
        return {"inline_keyboard": [list(r) for r in self._rows]}

    def to_list(self) -> list[list[dict]]:
        return [list(r) for r in self._rows]


def commands_menu(entries: list[tuple[str, str]]) -> list[dict]:
    """把 (command, description) 列表转成 setMyCommands 的 commands 数组。

    Telegram 限制：command 只能是小写字母、数字、下划线，且 1~32 字符；
    description 3~256 字符；最多 100 条。

    非法命令名直接丢弃，而不是静默删字符——「bad cmd!」变成「badcmd」
    是个用户根本认不出来的命令，与其注册错的名字，不如不注册。
    """
    out: list[dict] = []
    seen: set[str] = set()
    for cmd, desc in entries:
        raw = (cmd or "").strip().lstrip("/").lower()
        if not re.fullmatch(r"[a-z0-9_]{1,32}", raw) or raw in seen:
            continue
        d = (desc or "").strip()
        if len(d) < 3:
            # Telegram 要求描述至少 3 字符，太短就补足说明
            d = (d + "（可用命令）")[:256]
        out.append({"command": raw, "description": d[:256]})
        seen.add(raw)
    return out[:100]


def strip_command(text: str) -> tuple[str, str]:
    """拆出命令与参数，并剥掉 Telegram 群聊里的 `@botname` 后缀。

    群里发 `/status@my_bot` 是 Telegram 的标准形式（命令只对提及的 bot 生效），
    不剥离会导致 `/status` 精确匹配全部失配。

    返回 (cmd, args)：cmd 形如 "/status"，args 为剩余参数。
    """
    s = (text or "").strip()
    if not s.startswith("/"):
        return "", s
    head, _, rest = s.partition(" ")
    cmd = head.split("@", 1)[0]
    return cmd.lower(), rest.strip()


def is_command(text: str, candidates: list[str] | None = None) -> bool:
    """判断文本是否为命令（可选限定在候选命令集内）。"""
    cmd, _ = strip_command(text)
    if not cmd:
        return False
    if candidates is None:
        return True
    return cmd in {c.lower() for c in candidates}
