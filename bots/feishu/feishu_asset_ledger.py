"""feishu-asset-ledger：《设备台账》管家。

标准字段（见 ASSET_FIELDS）：
设备编号(text*) 设备名称(text*) 类型(select) 领用人(text) 领用日期(date)
保修到期(date) 状态(select) 备注(text) 最后更新(date)

覆盖设备全生命周期：入库 → 领用 → 归还 → 维修 → 报废，并按保修到期做预警。
"""
import re
from datetime import date

from core.bus import BaseBot
from core.utils import days_until, now_iso, truncate

from .bitable import BitableEngine, BitableError
from .cards import CardBuilder

ASSET_TABLE = "设备台账"

ASSET_FIELDS = [
    {"key": "设备编号", "type": "text", "required": True},
    {"key": "设备名称", "type": "text", "required": True},
    {"key": "类型", "type": "select", "options": ["笔记本", "台式机", "显示器", "手机", "平板", "外设", "网络设备", "其他"]},
    {"key": "领用人", "type": "text"},
    {"key": "领用日期", "type": "date"},
    {"key": "保修到期", "type": "date"},
    {"key": "状态", "type": "select", "options": ["在库", "使用中", "维修中", "已报废"]},
    {"key": "备注", "type": "text"},
    {"key": "最后更新", "type": "date"},
]


def parse_pairs(arg: str) -> dict:
    """解析 `编号=X 名称=Y` 键值对；值可含空格，直到下一个 `key=` 为止。"""
    out = {}
    for m in re.finditer(r'(\w+)=("([^"]*)"|.+?)(?=\s+\w+=|$)', arg):
        out[m.group(1)] = (m.group(3) if m.group(3) is not None else m.group(2)).strip()
    return out


class FeishuAssetLedger(BaseBot):
    bot_id = "feishu-asset-ledger"
    name = "设备资产台账"
    platform = "feishu"
    description = "设备入库、领用归还、保修预警与资产盘点"
    help_text = (
        "💻 设备台账：\n"
        "· 录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本 保修=2027-06-01\n"
        "· 设备列表 [状态]              按状态筛选（在库/使用中/维修中/已报废）\n"
        "· 领用 NB-001 张三             登记领用\n"
        "· 归还 NB-001                  归还入库\n"
        "· 报修 NB-001 / 修复 NB-001    维修状态流转\n"
        "· 报废 NB-001                  标记报废\n"
        "· 保修预警                     90 天内保修到期的设备"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None, bitable=None):
        super().__init__(db, bus, cfg)
        # bitable 可注入：simulate 用本地引擎，openapi 用真实多维表格引擎。
        # 两者接口完全一致，机器人代码不感知差异。
        self.bitable = bitable if bitable is not None else BitableEngine(db)
        self.bitable.create_table(ASSET_TABLE, ASSET_FIELDS)

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("设备列表") or low in ("/assets",):
            status = text.replace("设备列表", "").replace("/assets", "").strip()
            return [self.reply_card(self._list_card(status or None), text="设备台账")]
        if text.startswith("保修预警") or low in ("/assets/warranty",):
            return [self.reply_text(self._warranty())]
        if text.startswith("录入设备"):
            return [self._add(text[4:].strip())]
        for action, handler in (("领用", self._lend), ("归还", self._giveback),
                                ("报修", self._repair), ("修复", self._fixed), ("报废", self._scrap)):
            if text.startswith(action + " "):
                return [handler(text[len(action) + 1:].strip())]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    # ------------------------------------------------------------ 录入
    def _add(self, arg: str):
        pairs = parse_pairs(arg)
        code = pairs.pop("编号", None) or pairs.pop("设备编号", None)
        name = pairs.pop("名称", None) or pairs.pop("设备名称", None)
        if not code or not name:
            return self.reply_text("用法：录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本")
        fields = {
            "设备编号": code, "设备名称": name,
            "类型": pairs.pop("类型", "其他"),
            "状态": pairs.pop("状态", "在库"),
            "备注": pairs.pop("备注", ""),
            "最后更新": now_iso()[:10],
        }
        if pairs.get("保修"):
            fields["保修到期"] = pairs["保修"][:10]
        if pairs.get("领用人"):
            fields["领用人"] = pairs["领用人"]
            fields["领用日期"] = now_iso()[:10]
            fields["状态"] = "使用中"
        if self._find(code):
            return self.reply_text(f"设备编号「{code}」已存在，换一个编号或先删除旧记录。")
        try:
            rid = self.bitable.add_record(ASSET_TABLE, fields)
        except BitableError as e:
            return self.reply_text(f"录入失败：{e}")
        return self.reply_text(
            f"💻 已入库 #{rid}：{code} {name}（{fields['类型']}｜{fields['状态']}）"
            + (f"\n   保修至 {fields['保修到期']}" if fields.get("保修到期") else "")
        )

    # ------------------------------------------------------------ 流转
    def _find(self, code: str) -> dict | None:
        if not code:
            return None
        hits = self.bitable.find_records(ASSET_TABLE, keyword=code)
        for r in hits:
            if r["fields"].get("设备编号") == code:
                return r
        return hits[0] if hits else None

    def _patch(self, rec: dict, patch: dict, tip: str):
        patch["最后更新"] = now_iso()[:10]
        self.bitable.update_record(ASSET_TABLE, rec["id"], patch)
        return self.reply_text(tip)

    def _lend(self, arg: str):
        parts = arg.split()
        if len(parts) < 2:
            return self.reply_text("用法：领用 NB-001 张三")
        code, who = parts[0], " ".join(parts[1:])
        rec = self._find(code)
        if not rec:
            return self.reply_text(f"没有设备「{code}」。")
        if rec["fields"].get("状态") == "已报废":
            return self.reply_text(f"「{code}」已报废，不能领用。")
        return self._patch(rec, {"领用人": who, "领用日期": now_iso()[:10], "状态": "使用中"},
                           f"✅ 已登记领用：{rec['fields']['设备名称']} → {who}")

    def _giveback(self, arg: str):
        code = arg.strip()
        rec = self._find(code)
        if not rec:
            return self.reply_text(f"没有设备「{code}」。")
        who = rec["fields"].get("领用人") or "（未登记）"
        return self._patch(rec, {"领用人": "", "状态": "在库"},
                           f"✅ 已归还入库：{rec['fields']['设备名称']}（原领用人 {who}）")

    def _repair(self, arg: str):
        rec = self._find(arg.strip())
        if not rec:
            return self.reply_text(f"没有设备「{arg.strip()}」。")
        return self._patch(rec, {"状态": "维修中"}, f"🔧 已标记维修中：{rec['fields']['设备名称']}")

    def _fixed(self, arg: str):
        rec = self._find(arg.strip())
        if not rec:
            return self.reply_text(f"没有设备「{arg.strip()}」。")
        state = "使用中" if rec["fields"].get("领用人") else "在库"
        return self._patch(rec, {"状态": state}, f"✅ 维修完成：{rec['fields']['设备名称']} → {state}")

    def _scrap(self, arg: str):
        rec = self._find(arg.strip())
        if not rec:
            return self.reply_text(f"没有设备「{arg.strip()}」。")
        return self._patch(rec, {"状态": "已报废", "领用人": ""},
                           f"🗑 已标记报废：{rec['fields']['设备名称']}")

    # ------------------------------------------------------------ 查询
    def _list_card(self, status: str | None = None) -> dict:
        all_rows = self.bitable.list_records(ASSET_TABLE, limit=1000)
        if not all_rows:
            cb = CardBuilder("💻 设备台账", "grey")
            cb.markdown("还没有设备记录。")
            cb.markdown("用「录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本」添加。")
            return cb.build()
        rows = [r for r in all_rows if not status or r["fields"].get("状态") == status]
        counts: dict[str, int] = {}
        for r in all_rows:
            s = r["fields"].get("状态") or "未知"
            counts[s] = counts.get(s, 0) + 1
        expiring = [r for r in all_rows
                    if r["fields"].get("保修到期") and days_until(r["fields"]["保修到期"]) <= 30]
        tpl = "orange" if expiring else "blue"

        cb = CardBuilder(f"💻 设备台账 · {len(all_rows)} 台"
                         + (f"（{status}）" if status else ""), tpl)
        cb.fields([
            ("在库", f"**{counts.get('在库', 0)}**"),
            ("使用中", f"**{counts.get('使用中', 0)}**"),
            ("维修中", f"**{counts.get('维修中', 0)}**"),
            ("已报废", f"**{counts.get('已报废', 0)}**"),
        ], columns=4)
        cb.divider()

        icon_of = {"在库": "📦", "使用中": "👤", "维修中": "🔧", "已报废": "🗑"}
        show = rows[:14]
        cb.table(
            ["编号", "名称", "领用人", "状态"],
            [[f"{icon_of.get(f.get('状态'), '·')} {f.get('设备编号', '-')}",
              truncate(f.get("设备名称", ""), 18),
              f.get("领用人") or "-",
              f.get("状态", "-")]
             for f in (r["fields"] for r in show)],
            aligns=["left", "left", "left", "left"],
        )
        if len(rows) > len(show):
            cb.markdown(f"*（表格仅列前 {len(show)} 台，共 {len(rows)} 台）*")

        if expiring:
            cb.collapsible(
                f"🛡 保修 30 天内到期（{len(expiring)} 台）",
                [f"- {r['fields'].get('设备编号')} {r['fields'].get('设备名称')}："
                 f"{r['fields'].get('保修到期')}（{days_until(r['fields']['保修到期'])} 天）"
                 for r in expiring],
            )
        if expiring:
            cb.button("🛡 保修预警", {"action": "asset_warranty"}, "default")
        cb.note("领用需要指定使用人，用「领用 <编号> <姓名>」；归还/报修可直接点按钮")
        return cb.build()

    def _warranty_card(self) -> dict:
        rows = [r for r in self.bitable.list_records(ASSET_TABLE, limit=1000)
                if r["fields"].get("保修到期")]
        hit = []
        for r in rows:
            left = days_until(r["fields"]["保修到期"])
            if left <= 90:
                hit.append((left, r))
        cb = CardBuilder("🛡 保修预警", "orange" if hit else "green")
        if not hit:
            cb.markdown("未来 90 天内没有保修到期的设备。")
            return cb.build()
        hit.sort(key=lambda x: x[0])
        cb.fields([("需关注", f"**{len(hit)}** 台")], columns=1)
        cb.table(
            ["编号", "设备", "保修到期", "状态"],
            [[r["fields"].get("设备编号", "-"),
              truncate(r["fields"].get("设备名称", ""), 16),
              r["fields"].get("保修到期"),
              f"已过保 {-left} 天" if left < 0 else f"剩 {left} 天"]
             for left, r in hit],
            aligns=["left", "left", "left", "right"],
        )
        cb.note("过保设备建议评估续保或更换")
        return cb.build()

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户") -> list:
        action = cb.get("action")
        if action == "asset_warranty":
            return [self.reply_card(self._warranty_card(), text="保修预警")]
        # 用引擎的 parse_id：本地模式返回 int，真实飞书模式返回 recxxxxx 字符串
        rid = self.bitable.parse_id(cb.get("record_id"))
        if not rid:
            return [self.reply_text("回调缺少设备 ID")]
        rec = self.bitable.get_record(ASSET_TABLE, rid)
        if not rec:
            return [self.reply_text(f"设备 #{rid} 不存在")]
        code = rec["fields"].get("设备编号", "")
        if action == "asset_return":
            self.bitable.update_record(ASSET_TABLE, rid, {
                "领用人": "", "状态": "在库", "最后更新": now_iso()[:10]})
        elif action == "asset_repair":
            self.bitable.update_record(ASSET_TABLE, rid, {
                "状态": "维修中", "最后更新": now_iso()[:10]})
        elif action == "asset_scrap":
            self.bitable.update_record(ASSET_TABLE, rid, {
                "状态": "已报废", "领用人": "", "最后更新": now_iso()[:10]})
        else:
            return [self.reply_text(f"未知卡片动作：{action}")]
        self.db.audit(user_name, self.bot_id, "asset_callback", f"{code} {action}")
        return [self.reply_card(self._list_card(), text=f"{code} 状态已更新")]

    def _list(self, status: str | None = None) -> str:
        rows = self.bitable.list_records(ASSET_TABLE, limit=1000)
        if not rows:
            return "设备台账还是空的。发「录入设备 编号=NB-001 名称=MacBook」开始。"
        if status:
            rows = [r for r in rows if r["fields"].get("状态") == status]
            if not rows:
                return f"没有状态为「{status}」的设备。"
        rows.sort(key=lambda r: (r["fields"].get("状态") != "使用中", r["fields"].get("设备编号", "")))
        counts: dict[str, int] = {}
        for r in self.bitable.list_records(ASSET_TABLE, limit=1000):
            s = r["fields"].get("状态") or "未知"
            counts[s] = counts.get(s, 0) + 1
        head = "｜".join(f"{k} {v}" for k, v in counts.items())
        lines = [f"💻 设备台账（{len(rows)} 台｜{head}）"]
        for r in rows:
            f = r["fields"]
            icon = {"在库": "📦", "使用中": "👤", "维修中": "🔧", "已报废": "🗑"}.get(f.get("状态"), "·")
            who = f" → {f['领用人']}" if f.get("领用人") else ""
            warn = ""
            if f.get("保修到期"):
                left = days_until(f["保修到期"])
                if left < 0:
                    warn = "（过保）"
                elif left <= 30:
                    warn = f"（保修剩 {left} 天）"
            lines.append(f"  {icon} {f.get('设备编号', '-'):<10} {truncate(f.get('设备名称', ''), 18)}{who}{warn}")
        return "\n".join(lines)

    def _warranty(self) -> str:
        rows = [r for r in self.bitable.list_records(ASSET_TABLE, limit=1000) if r["fields"].get("保修到期")]
        hit = []
        for r in rows:
            left = days_until(r["fields"]["保修到期"])
            if left <= 90:
                hit.append((left, r))
        if not hit:
            return "未来 90 天内没有保修到期的设备。"
        hit.sort(key=lambda x: x[0])
        lines = [f"🛡 保修预警（{len(hit)} 台）："]
        for left, r in hit:
            f = r["fields"]
            state = f"已过保 {abs(left)} 天" if left < 0 else f"剩 {left} 天"
            lines.append(f"  · {f['设备编号']} {f['设备名称']}（{f['保修到期']}，{state}）")
        return "\n".join(lines)

    def scheduled_jobs(self) -> list[dict]:
        return [{"id": "feishu_asset_monthly", "desc": "每月 2 日保修与资产盘点"}]

    def scheduled(self, now=None) -> list:
        text = self._warranty()
        if "没有保修到期" in text:
            return []
        return [self.reply_text(text)]
