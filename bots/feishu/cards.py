"""飞书交互卡片构造器（本地仿真飞书 card schema 2.0）。

卡片 JSON 同时供：仿真通道回复、Web 控制台渲染（按钮可点击触发
card_callback）、测试断言。
"""
from dataclasses import dataclass, field


@dataclass
class CardBuilder:
    title: str
    template: str = "blue"   # blue/green/red/orange/grey/teal/yellow
    _md: list = field(default_factory=list)
    _buttons: list = field(default_factory=list)
    _notes: list = field(default_factory=list)

    def markdown(self, content: str) -> "CardBuilder":
        self._md.append(content)
        return self

    def kv_line(self, label: str, value, sep: str = "：") -> "CardBuilder":
        self._md.append(f"**{label}**{sep}{value}")
        return self

    def button(self, text: str, value: dict, btn_type: str = "primary") -> "CardBuilder":
        self._buttons.append({
            "tag": "button",
            "text": {"tag": "plain_text", "content": text},
            "type": btn_type,
            "value": value,
        })
        return self

    def note(self, text: str) -> "CardBuilder":
        self._notes.append(text)
        return self

    def build(self) -> dict:
        elements = []
        for md in self._md:
            elements.append({"tag": "markdown", "content": md})
        if self._buttons:
            elements.append({"tag": "action", "actions": self._buttons})
        if self._notes:
            elements.append({
                "tag": "note",
                "elements": [{"tag": "plain_text", "content": n} for n in self._notes],
            })
        return {
            "schema": "2.0",
            "header": {"title": {"tag": "plain_text", "content": self.title}, "template": self.template},
            "elements": elements or [{"tag": "markdown", "content": "（空卡片）"}],
        }


def header_template_for_status(status: str) -> str:
    return {
        "正常": "green",
        "30天内临期": "orange",
        "7天内紧急": "red",
        "已过期": "red",
        "已续费待确认": "yellow",
    }.get(status, "grey")


def toast(content: str, toast_type: str = "success") -> dict:
    """回调返回的轻提示结构（仿真）。"""
    return {"type": toast_type, "content": content}
