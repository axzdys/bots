"""wx-recipe-book：菜谱本。

记录菜谱（食材/步骤），支持按食材搜索、随机推荐、做饭次数统计。
"""
import random
import re
from datetime import date

from core.utils import truncate
from .wx_base import WxBot


def _split_items(raw: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,，、;；]+", raw or "") if x.strip()]


class WxRecipeBook(WxBot):
    bot_id = "wx-recipe-book"
    name = "菜谱本"
    description = "记录菜谱、按食材搜索、随机推荐与做饭统计"
    help_text = (
        "🍳 菜谱本：\n"
        "· 菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋;下番茄\n"
        "· 菜谱 番茄                     按菜名或食材搜索\n"
        "· 菜谱列表                      全部菜谱\n"
        "· 今天吃什么                    随机推荐（优先久没做的）\n"
        "· 做了 番茄炒蛋                 记录做了一次"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("菜谱列表") or low in ("/recipes",):
            return [self.reply_text(self._list())]
        if text.startswith("今天吃什么") or text.startswith("吃什么") or low in ("/eat",):
            return [self.reply_text(self._random())]
        if text.startswith("做了"):
            return [self._cooked(text[2:].strip())]
        if text.startswith("菜谱 "):
            arg = text[3:].strip()
            if "食材=" in arg or "步骤=" in arg:
                return [self._create(arg)]
            hit = self._find(arg)
            if hit:
                return [self.reply_text(self._detail(hit))]
            return [self.reply_text(f"没找到「{arg}」相关的菜谱。")]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _recipes(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "recipe", limit=500)

    def _find(self, key: str) -> dict | None:
        rows = self._recipes()
        if key.isdigit():
            for r in rows:
                if r["id"] == int(key):
                    return r
        for r in rows:
            if r["data"].get("name") == key:
                return r
        for r in rows:
            if key and key in r["data"].get("name", ""):
                return r
        # 再按食材匹配
        for r in rows:
            if any(key in ing for ing in r["data"].get("ingredients") or []):
                return r
        return None

    # ------------------------------------------------------------ 新建
    def _create(self, arg: str):
        name = re.split(r"\s+", arg, maxsplit=1)[0]
        if not name:
            return self.reply_text("用法：菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋")
        im = re.search(r"食材=([^\s]+(?:\s*[,，、]\s*[^\s]+)*)", arg)
        sm = re.search(r"步骤=(.+)$", arg)
        ingredients = _split_items(im.group(1)) if im else []
        steps_raw = sm.group(1) if sm else ""
        steps = [s.strip(" 1234567890.、）)") for s in re.split(r"[;；]|(?<=[。！!])\s*", steps_raw) if s.strip()]
        data = {
            "name": name, "ingredients": ingredients, "steps": steps,
            "times": 0, "last_cooked": None, "created": date.today().isoformat(),
        }
        exists = [r for r in self._recipes() if r["data"].get("name") == name]
        if exists:
            self.db.update_record(exists[0]["id"], data)
            rid, action = exists[0]["id"], "已更新"
        else:
            rid, action = self.db.add_record(self.bot_id, "recipe", data), "已收录"
        ing_str = "、".join(ingredients) if ingredients else "（未填食材）"
        return self.reply_text(f"🍳 {action}菜谱 #{rid}：{name}\n   食材：{ing_str}｜步骤 {len(steps)} 步")

    # ------------------------------------------------------------ 查看
    def _detail(self, r: dict) -> str:
        d = r["data"]
        lines = [f"🍳 {d['name']}（#{r['id']}）"]
        if d.get("ingredients"):
            lines.append("  食材：" + "、".join(d["ingredients"]))
        if d.get("steps"):
            lines.append("  做法：")
            for i, s in enumerate(d["steps"], 1):
                lines.append(f"    {i}. {s}")
        times = d.get("times") or 0
        tail = f"  已做 {times} 次" if times else "  还没做过"
        if d.get("last_cooked"):
            tail += f"，上次 {d['last_cooked']}"
        lines.append(tail)
        return "\n".join(lines)

    def _list(self) -> str:
        rows = self._recipes()
        if not rows:
            return "菜谱本还是空的。发「菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋」试试。"
        lines = [f"🍳 菜谱本（{len(rows)} 道）："]
        for r in sorted(rows, key=lambda x: -(x["data"].get("times") or 0)):
            d = r["data"]
            times = d.get("times") or 0
            mark = f" ×{times}" if times else ""
            ing = "/".join((d.get("ingredients") or [])[:3])
            lines.append(f"  #{r['id']} {truncate(d['name'], 12)}{mark}  {truncate(ing, 20)}")
        return "\n".join(lines)

    def _random(self) -> str:
        rows = self._recipes()
        if not rows:
            return "菜谱本空的，先收录几道菜。"
        # 优先选很久没做的：按 last_cooked 升序取前 1/3 再随机
        rows.sort(key=lambda r: r["data"].get("last_cooked") or "0000-00-00")
        pool = rows[: max(1, len(rows) // 3)]
        pick = random.choice(pool)
        d = pick["data"]
        lines = [f"🎲 今天吃：{d['name']}"]
        if d.get("ingredients"):
            lines.append("  需要：" + "、".join(d["ingredients"]))
        if d.get("steps"):
            lines.append(f"  做法共 {len(d['steps'])} 步，" + d["steps"][0])
        lines.append(f"  （做完发「做了 {d['name']}」）")
        return "\n".join(lines)

    def _cooked(self, name: str):
        r = self._find(name)
        if not r:
            return self.reply_text(f"没找到菜谱「{name}」。")
        d = r["data"]
        patch = {"times": int(d.get("times") or 0) + 1, "last_cooked": date.today().isoformat()}
        self.db.update_record(r["id"], patch)
        return self.reply_text(f"✅ 已记录：{d['name']} 第 {patch['times']} 次出锅")
