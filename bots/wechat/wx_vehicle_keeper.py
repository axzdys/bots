"""wx-vehicle-keeper：车辆与证件到期管家。

统一管理两类「定期到期」事项：
- 车辆：保养、保险、年检、轮胎/刹车片等按里程或时间更换
- 证件：身份证、护照、签证、驾照、健康证等有效期

支持「完成」后按周期自动顺延，避免每次手动改日期。
"""
import re
from datetime import date, timedelta

from core.utils import add_months, days_until, fmt_date, parse_cn_date, truncate
from .wx_base import WxBot

KINDS = {
    "车辆": ["保养", "保险", "年检", "车险", "交强险", "商业险", "轮胎", "刹车", "电池"],
    "证件": ["身份证", "护照", "签证", "驾照", "驾驶证", "健康证", "居住证", "港澳通行证", "台湾通行证"],
}


def guess_kind(name: str) -> str:
    low = name or ""
    for kind, kws in KINDS.items():
        if any(k in low for k in kws):
            return kind
    return "车辆"


class WxVehicleKeeper(WxBot):
    bot_id = "wx-vehicle-keeper"
    name = "车辆与证件管家"
    description = "保养/保险/年检与各类证件到期提醒，完成后自动顺延"
    help_text = (
        "🚗 车辆与证件管家：\n"
        "· 车辆 保养 到期 2027-03-01 周期12月\n"
        "· 车辆 保险 到期 2026-12-20 周期12月\n"
        "· 证件 驾照 到期 2028-06-15\n"
        "· 证件 护照 到期 2031-09-30 周期120月\n"
        "· 到期                          90 天内到期清单\n"
        "· 完成 保养                     标记完成（按周期自动顺延下次）\n"
        "· 车辆列表 / 证件列表            分类查看"
    )

    def handle(self, msg):
        raw = (msg.text or "").strip()
        # 口语归一化：把「帮我查一下XX」还原成「XX」，让下面的匹配能命中
        text = self.parse_spoken(raw)
        low = raw.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("到期") or low in ("/expiry",):
            return [self.reply_text(self._due_list(90))]
        if text.startswith("车辆列表"):
            return [self.reply_text(self._list_by_kind("车辆"))]
        if text.startswith("证件列表"):
            return [self.reply_text(self._list_by_kind("证件"))]
        if text.startswith("完成"):
            return [self._done(text[2:].strip())]
        if text.startswith("车辆 "):
            return [self._add(text[3:].strip(), "车辆")]
        if text.startswith("证件 "):
            return [self._add(text[3:].strip(), "证件")]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 数据
    def _items(self) -> list[dict]:
        return self.db.find_records(self.bot_id, "expiry", limit=300)

    def _find(self, key: str) -> dict | None:
        rows = self._items()
        if key.isdigit():
            for r in rows:
                if r["id"] == int(key):
                    return r
        for r in rows:
            if r["data"].get("name") == key:
                return r
        hits = [r for r in rows if key and key in r["data"].get("name", "")]
        return hits[0] if hits else None

    # ------------------------------------------------------------ 新建
    def _add(self, arg: str, kind_hint: str):
        parts = arg.split()
        if not parts:
            return self.reply_text(f"用法：{kind_hint} 保养 到期 2027-03-01 周期12月")
        name = parts[0]
        rest = " ".join(parts[1:])
        due = None
        dm = re.search(r"到期\s*(\S+)", rest)
        if dm:
            d = parse_cn_date(dm.group(1), date.today())
            due = d if d else None
        else:
            due = parse_cn_date(rest, date.today())
        if due is None:
            return self.reply_text("没识别出到期日。写法：车辆 保养 到期 2027-03-01 周期12月")
        cm = re.search(r"周期\s*(\d+)\s*(月|年)", rest)
        cycle_months = None
        if cm:
            cycle_months = int(cm.group(1)) * (12 if cm.group(2) == "年" else 1)
        kind = kind_hint or guess_kind(name)
        exists = self._find(name)
        data = {
            "kind": kind, "name": name, "due": due.isoformat(), "cycle_months": cycle_months,
            "last_done": None, "note": "", "created": date.today().isoformat(),
        }
        if exists and exists["data"].get("name") == name:
            self.db.update_record(exists["id"], data)
            rid, action = exists["id"], "已更新"
        else:
            rid, action = self.db.add_record(self.bot_id, "expiry", data), "已添加"
        cycle_str = f"｜周期 {cycle_months} 个月" if cycle_months else ""
        left = days_until(due)
        warn = "（已过期）" if left < 0 else (f"（还有 {left} 天）" if left <= 30 else "")
        return self.reply_text(f"✅ {action}{kind}事项 #{rid}：{name} 到期 {due.isoformat()}{cycle_str}{warn}")

    # ------------------------------------------------------------ 完成与顺延
    def _done(self, key: str):
        r = self._find(key)
        if not r:
            return self.reply_text(f"没有找到「{key}」。")
        d = r["data"]
        today = date.today()
        cycle = d.get("cycle_months")
        if cycle:
            base = date.fromisoformat(d["due"]) if d.get("due") else today
            # 若已过期很久，从今天起算，避免越顺延越落后
            next_due = add_months(base if base > today else today, int(cycle))
        else:
            next_due = None
        patch = {"last_done": today.isoformat()}
        if next_due:
            patch["due"] = next_due.isoformat()
        self.db.update_record(r["id"], patch)
        if next_due:
            return self.reply_text(
                f"✅ 已完成：{d['name']}（{today.isoformat()}）\n"
                f"   下次到期 {next_due.isoformat()}，还剩 {days_until(next_due)} 天"
            )
        return self.reply_text(f"✅ 已完成：{d['name']}（未设周期，记得手动更新到期日）")

    # ------------------------------------------------------------ 查看
    def _list_by_kind(self, kind: str) -> str:
        rows = [r for r in self._items() if r["data"].get("kind") == kind]
        if not rows:
            return f"还没有{kind}记录。"
        rows.sort(key=lambda r: r["data"].get("due") or "9999")
        lines = [f"{'🚗' if kind == '车辆' else '🪪'} {kind}事项（{len(rows)}）："]
        today = date.today()
        for r in rows:
            d = r["data"]
            left = days_until(d["due"]) if d.get("due") else None
            if left is None:
                flag = ""
            elif left < 0:
                flag = f" 🔴已过期 {abs(left)} 天"
            elif left <= 30:
                flag = f" 🟠{left} 天"
            else:
                flag = f" {left} 天"
            cycle = f"／{d['cycle_months']}月" if d.get("cycle_months") else ""
            lines.append(f"  #{r['id']} {truncate(d['name'], 14)} → {d.get('due') or '-'}{cycle}{flag}")
        return "\n".join(lines)

    def _due_list(self, days: int = 90) -> str:
        rows = [r for r in self._items() if r["data"].get("due")]
        hit = []
        for r in rows:
            left = days_until(r["data"]["due"])
            if left <= days:
                hit.append((left, r))
        if not hit:
            return f"未来 {days} 天内没有到期事项，安心。"
        hit.sort(key=lambda x: x[0])
        lines = [f"🔔 {days} 天内到期（{len(hit)}）："]
        for left, r in hit:
            d = r["data"]
            icon = "🚗" if d.get("kind") == "车辆" else "🪪"
            state = f"已过期 {abs(left)} 天" if left < 0 else ("今天到期" if left == 0 else f"{left} 天后")
            lines.append(f"  {icon} {d['name']}（{d['due']}，{state}）")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "wx_vehicle_monthly", "desc": "每月 1 日检查 90 天内到期的车辆/证件事项"}]

    def scheduled(self, now=None) -> list:
        text = self._due_list(30)
        if "没有到期" in text:
            return []
        return [self.reply_text(text)]
