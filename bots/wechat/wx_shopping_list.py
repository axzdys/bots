"""wx-shopping-list：购物清单。

多份清单（买菜/日用/网购），支持快速添加、勾选、清空与剩余数量统计。
"""
import re
from datetime import date

from core.utils import truncate
from .wx_base import WxBot


class WxShoppingList(WxBot):
    bot_id = "wx-shopping-list"
    name = "购物清单"
    description = "多份购物清单、快速添加勾选、剩余待买统计"
    help_text = (
        "🛒 购物清单：\n"
        "· 清单 买菜                     新建或查看清单\n"
        "· 清单列表                      所有清单及待买数量\n"
        "· 加 买菜 西红柿 2斤             添加到指定清单\n"
        "· 买 西红柿                     勾选已买（自动找所在清单）\n"
        "· 清空 买菜                     清除已勾选项\n"
        "· 删清单 买菜"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("清单列表") or low in ("/lists",):
            return [self.reply_text(self._all_lists())]
        if text.startswith("删清单") or text.startswith("删除清单"):
            name = text.replace("删清单", "").replace("删除清单", "").strip()
            return [self._delete_list(name)]
        if text.startswith("清空"):
            return [self._clear(text[2:].strip())]
        if text.startswith("加 "):
            return [self._add(text[2:].strip())]
        if text.startswith("买 ") or text.startswith("买了"):
            return [self._check(text[1:].strip() if text.startswith("买 ") else text[2:].strip())]
        if text.startswith("清单 "):
            return [self._open(text[3:].strip())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _lists(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "list", limit=100)

    def _items(self, list_name: str | None = None) -> list[dict]:
        rows = self.db.find_records(self.bot_id, "item", limit=1000)
        if list_name:
            rows = [r for r in rows if r["data"].get("list") == list_name]
        return rows

    def _find_list(self, name: str) -> dict | None:
        for r in self._lists():
            if r["data"].get("name") == name:
                return r
        hits = [r for r in self._lists() if name and name in r["data"].get("name", "")]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 清单
    def _open(self, name: str):
        if not name:
            return self.reply_text("用法：清单 买菜")
        lr = self._find_list(name)
        if not lr:
            if len(self._lists()) >= 30:
                return self.reply_text("清单太多了，先删几个不用的。")
            self.db.add_record(self.bot_id, "list", {"name": name, "created": date.today().isoformat()})
            return self.reply_text(f"🛒 已创建清单「{name}」，发「加 {name} 西红柿 2斤」添加物品。")
        items = self._items(lr["data"]["name"])
        if not items:
            return self.reply_text(f"🛒 清单「{name}」还是空的。")
        pending = [r for r in items if not r["data"].get("done")]
        done = [r for r in items if r["data"].get("done")]
        lines = [f"🛒 {name}（待买 {len(pending)}，已买 {len(done)}）"]
        for r in pending:
            d = r["data"]
            qty = f" {d['qty']}" if d.get("qty") else ""
            lines.append(f"  ⬜ {d['title']}{qty}")
        if done:
            lines.append("  ——— 已买 ———")
            for r in done:
                lines.append(f"  ✅ {r['data']['title']}")
        return [self.reply_text("\n".join(lines))]

    def _all_lists(self) -> str:
        lists = self._lists()
        if not lists:
            return "还没有清单。发「清单 买菜」创建第一个。"
        lines = [f"🛒 全部清单（{len(lists)}）："]
        for lr in lists:
            name = lr["data"]["name"]
            items = self._items(name)
            pending = len([r for r in items if not r["data"].get("done")])
            total = len(items)
            lines.append(f"  · {truncate(name, 16)}：待买 {pending} / 共 {total}")
        return "\n".join(lines)

    def _add(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：加 买菜 西红柿 2斤")
        list_name, rest = parts[0], parts[1:]
        lr = self._find_list(list_name)
        if not lr:
            self.db.add_record(self.bot_id, "list", {"name": list_name, "created": date.today().isoformat()})
            lr = self._find_list(list_name)
        # 最后一段像数量（2斤/3个/1.5kg）就拆出来
        qty = ""
        if rest and re.fullmatch(r"\d+(?:\.\d+)?\s*(斤|个|袋|盒|瓶|包|kg|g|升|L|只|条|块)", rest[-1]):
            qty = rest[-1]
            rest = rest[:-1]
        title = " ".join(rest) or qty
        if not title:
            return self.reply_text("要买什么？写成「加 买菜 西红柿 2斤」")
        existing = [r for r in self._items(list_name)
                    if r["data"].get("title") == title and not r["data"].get("done")]
        if existing:
            return self.reply_text(f"「{title}」已经在「{list_name}」的待买清单里了。")
        self.db.add_record(self.bot_id, "item", {
            "list": list_name, "title": title, "qty": qty, "done": False,
            "added": date.today().isoformat(),
        })
        left = len([r for r in self._items(list_name) if not r["data"].get("done")])
        return self.reply_text(f"🛒 已加入「{list_name}」：{title}{' ' + qty if qty else ''}（待买 {left} 项）")

    def _check(self, title: str):
        if not title:
            return self.reply_text("用法：买 西红柿")
        hits = [r for r in self._items() if not r["data"].get("done")
                and (r["data"].get("title") == title or title in r["data"].get("title", ""))]
        if not hits:
            return self.reply_text(f"待买清单里没有「{title}」。")
        r = hits[0]
        self.db.update_record(r["id"], {"done": True, "done_at": date.today().isoformat()})
        list_name = r["data"]["list"]
        left = len([x for x in self._items(list_name) if not x["data"].get("done")])
        tail = "清单清空啦 🎉" if left == 0 else f"还剩 {left} 项"
        return self.reply_text(f"✅ 已买：{r['data']['title']}（{list_name}，{tail}）")

    def _clear(self, list_name: str):
        if not list_name:
            return self.reply_text("用法：清空 买菜")
        done = [r for r in self._items(list_name) if r["data"].get("done")]
        if not done:
            return self.reply_text(f"「{list_name}」没有已买的物品需要清理。")
        for r in done:
            self.db.delete_record(r["id"])
        return self.reply_text(f"🧹 已清理「{list_name}」中 {len(done)} 项已买物品")

    def _delete_list(self, name: str):
        lr = self._find_list(name)
        if not lr:
            return self.reply_text(f"没有清单「{name}」。")
        real = lr["data"]["name"]
        for r in self._items(real):
            self.db.delete_record(r["id"])
        self.db.delete_record(lr["id"])
        return self.reply_text(f"🗑 已删除清单「{real}」及其全部物品")
