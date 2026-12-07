"""飞书交互卡片构造器（本地仿真飞书 card schema 2.0）。

卡片 JSON 同时供三处使用：仿真通道回复、Web 控制台渲染（按钮可点击触发
card_callback）、测试断言。

支持的元素（对齐飞书 schema 2.0 命名，便于真实通道直接发送）：
- markdown            富文本段落（支持 **加粗**、`| 表格 |`、<font> 着色）
- column_set          分栏字段（信息密度翻倍，飞书原生双列/三列布局）
- hr                  分割线
- collapsible_panel   折叠面板（长清单默认收起）
- action              按钮组
- note                底部灰色小字
"""
from dataclasses import dataclass, field


@dataclass
class CardBuilder:
    title: str
    template: str = "blue"   # blue/green/red/orange/grey/teal/yellow
    _elements: list = field(default_factory=list)
    _pending_buttons: list = field(default_factory=list)

    # -- 基础
    def markdown(self, content: str) -> "CardBuilder":
        self._flush_buttons()
        self._elements.append({"tag": "markdown", "content": content})
        return self

    def kv_line(self, label: str, value, sep: str = "：") -> "CardBuilder":
        return self.markdown(f"**{label}**{sep}{value}")

    def divider(self) -> "CardBuilder":
        self._flush_buttons()
        self._elements.append({"tag": "hr"})
        return self

    # -- 分栏字段：飞书里最常用的信息排布方式
    def fields(self, pairs: list[tuple[str, str]], columns: int = 2) -> "CardBuilder":
        """把 (标签, 值) 排成多列，每行 columns 个。

        生成标准 column_set：每个 column 内是「**标签**\\n值」的 markdown。
        """
        self._flush_buttons()
        columns = max(1, min(int(columns or 1), 5))
        for i in range(0, len(pairs), columns):
            chunk = pairs[i:i + columns]
            cols = []
            for label, value in chunk:
                cols.append({
                    "tag": "column",
                    "width": "weighted",
                    "weight": 1,
                    "vertical_align": "top",
                    "elements": [{
                        "tag": "markdown",
                        "content": f"**{label}**\n{'' if value is None else value}",
                    }],
                })
            self._elements.append({
                "tag": "column_set",
                "flex_mode": "none",
                "background_style": "default",
                "horizontal_spacing": "default",
                "columns": cols,
            })
        return self

    # -- 表格：飞书卡片用 markdown 表格渲染
    def table(self, headers: list[str], rows: list[list], aligns: list[str] | None = None) -> "CardBuilder":
        if not headers:
            return self
        aligns = aligns or ["left"] * len(headers)
        sep = []
        for a in aligns:
            sep.append({"left": ":---", "center": ":---:", "right": "---:"}.get(a, ":---"))
        lines = ["| " + " | ".join(str(h) for h in headers) + " |",
                 "| " + " | ".join(sep) + " |"]
        for row in rows:
            cells = [("" if c is None else str(c)) for c in row]
            lines.append("| " + " | ".join(cells) + " |")
        return self.markdown("\n".join(lines))

    # -- 折叠面板：长清单默认收起，避免卡片刷屏
    def collapsible(self, title: str, lines: list[str], expanded: bool = False) -> "CardBuilder":
        self._flush_buttons()
        self._elements.append({
            "tag": "collapsible_panel",
            "expanded": bool(expanded),
            "header": {
                "title": {"tag": "markdown", "content": title},
                "vertical_align": "center",
                "icon": {"tag": "standard_icon", "token": "down-small-ccm_outlined", "size": "16px 16px"},
                "icon_position": "right",
                "icon_expanded_angle": -180,
            },
            "elements": [{"tag": "markdown", "content": ln} for ln in lines] or
                        [{"tag": "markdown", "content": "（空）"}],
        })
        return self

    # -- 按钮
    def button(self, text: str, value: dict, btn_type: str = "primary") -> "CardBuilder":
        self._pending_buttons.append({
            "tag": "button",
            "text": {"tag": "plain_text", "content": text},
            "type": btn_type,
            "value": value,
        })
        return self

    def buttons(self, items: list[tuple[str, dict, str]]) -> "CardBuilder":
        """一次加一组按钮：[(文案, value, 类型), ...]。"""
        for text, value, btn_type in items:
            self.button(text, value, btn_type)
        return self

    def note(self, text: str) -> "CardBuilder":
        self._flush_buttons()
        self._elements.append({
            "tag": "note",
            "elements": [{"tag": "plain_text", "content": text}],
        })
        return self

    # -- 收尾
    def _flush_buttons(self) -> None:
        if self._pending_buttons:
            self._elements.append({"tag": "action", "actions": self._pending_buttons})
            self._pending_buttons = []

    def build(self) -> dict:
        self._flush_buttons()
        return {
            "schema": "2.0",
            "header": {"title": {"tag": "plain_text", "content": self.title}, "template": self.template},
            "elements": self._elements or [{"tag": "markdown", "content": "（空卡片）"}],
        }


def header_template_for_status(status: str) -> str:
    return {
        "正常": "green",
        "30天内临期": "orange",
        "30天内到期": "orange",
        "7天内紧急": "red",
        "已过期": "red",
        "已续费待确认": "yellow",
        "已续签待确认": "yellow",
        "待补全2FA": "yellow",
        "建议改密": "orange",
        "已停用": "grey",
        "已报废": "grey",
        "使用中": "green",
        "在库": "blue",
        "维修中": "orange",
    }.get(status, "grey")


def toast(content: str, toast_type: str = "success") -> dict:
    """回调返回的轻提示结构（仿真）。"""
    return {"type": toast_type, "content": content}


# ---------------------------------------------------------------- 常用卡片
def confirm_card(title: str, lines: list[str], record_id: int, action: str,
                 ok_text: str = "确认", ok_type: str = "primary",
                 cancel_value: dict | None = None) -> dict:
    """「确认 / 取消」双按钮卡片，用于有副作用的操作。"""
    cb = CardBuilder(title, "orange")
    for ln in lines:
        cb.markdown(ln)
    cb.button(ok_text, {"action": action, "record_id": record_id}, ok_type)
    if cancel_value is not None:
        cb.button("取消", cancel_value, "default")
    return cb.build()


def result_card(title: str, text: str, template: str = "green",
                buttons: list[tuple[str, dict, str]] | None = None) -> dict:
    """操作结果卡片：一条结论 + 可选后续动作。"""
    cb = CardBuilder(title, template)
    cb.markdown(text)
    if buttons:
        cb.buttons(buttons)
    return cb.build()
