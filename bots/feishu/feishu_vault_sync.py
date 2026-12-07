"""feishu-vault-sync：《账号资产表》安全记录员 —— 加密写入、脱敏检索、安全提示。

安全规则：
- 密码/敏感凭证入库前用 CryptoBox 加密为 ENC:v1:...，库与日志不落明文；
- 任何聊天回复不回显明文凭证（提供「凭证校验」做比对，只回答 是/否）；
- 查询结果默认脱敏展示（账号/邮箱/地址遮罩），并附安全状态提示
  （未开启 2FA → 待补全2FA）。
"""
import re
from datetime import date

from core.bus import BaseBot
from core.crypto import CryptoBox, CryptoError, mask_email, mask_token, mask_url, mask_account
from core.utils import truncate

from .bitable import BitableEngine, BitableError
from .cards import CardBuilder

VAULT_TABLE = "账号资产表"

VAULT_FIELDS = [
    {"key": "平台/服务名称", "type": "text", "required": True},
    {"key": "账号/用户名", "type": "text"},
    {"key": "绑定邮箱", "type": "email"},
    {"key": "分类标签", "type": "select",
     "options": ["开发运维", "云服务", "社交邮箱", "购物/生活", "媒体/订阅", "其他"]},
    {"key": "登录地址", "type": "url"},
    {"key": "2FA/验证方式", "type": "select",
     "options": ["验证器App(TOTP)", "邮箱验证码", "短信验证", "硬件密钥", "未开启"]},
    {"key": "加密凭证/密码提示", "type": "secret"},
    {"key": "安全状态", "type": "select",
     "options": ["正常", "建议改密", "待补全2FA", "已停用"]},
    {"key": "最近修改时间", "type": "date"},
    {"key": "备注", "type": "text"},
]

# 录入参数键别名 -> 表字段
KEY_ALIAS = {
    "平台": "平台/服务名称", "平台名称": "平台/服务名称", "服务": "平台/服务名称",
    "账号": "账号/用户名", "用户名": "账号/用户名",
    "邮箱": "绑定邮箱", "绑定邮箱": "绑定邮箱",
    "分类": "分类标签", "分类标签": "分类标签",
    "地址": "登录地址", "登录地址": "登录地址", "url": "登录地址",
    "2fa": "2FA/验证方式", "2FA": "2FA/验证方式", "验证方式": "2FA/验证方式",
    "密码": "加密凭证/密码提示", "凭证": "加密凭证/密码提示", "密码提示": "加密凭证/密码提示",
    "备注": "备注",
    "安全状态": "安全状态",
}

SENSITIVE_KEYS = ("加密凭证/密码提示",)


class FeishuVaultSync(BaseBot):
    bot_id = "feishu-vault-sync"
    name = "账号资产表安全记录员"
    platform = "feishu"
    description = "账号录入加密写入、脱敏查询、2FA 安全提示"
    help_text = (
        "🔐 账号管家指令：\n"
        "· 录入账号 平台=GitHub 账号=octocat 邮箱=me@x.com 分类=开发运维 地址=https://github.com 2FA=验证器App(TOTP) 密码=p@ss\n"
        "· 查账号 <平台/账号/邮箱关键词>   脱敏展示查询结果\n"
        "· 账号列表 [分类]                 台账浏览\n"
        "· 更新账号 <id> 字段=值 ...       更新记录（密码自动加密）\n"
        "· 标记改密 <id> | 标记停用 <id>   维护安全状态\n"
        "· 凭证校验 <id> <内容>            校验凭证是否匹配（只答 是/否）\n"
        "🔒 安全规则：凭证加密存储，聊天与日志永不回显明文。"
    )

    def __init__(self, db, bus=None, cfg: dict | None = None, bitable=None):
        super().__init__(db, bus, cfg)
        # bitable 可注入：simulate 用本地引擎，openapi 用真实多维表格引擎。
        # 两者接口完全一致，机器人代码不感知差异。
        self.bitable = bitable if bitable is not None else BitableEngine(db)
        self.bitable.create_table(VAULT_TABLE, VAULT_FIELDS)
        key = self.cfg.get("master_key")
        if not key:
            from core.config import env_str

            key = env_str("ENCRYPTION_MASTER_KEY", "dev-default-key-please-change")
        self.crypto = CryptoBox(key)

    # ------------------------------------------------------------ 录入
    def _parse_pairs(self, arg: str) -> dict:
        pairs = {}
        for m in re.finditer(r"([^\s=]+)=([^\s]*)", arg):
            k, v = m.group(1), m.group(2)
            field = KEY_ALIAS.get(k) or KEY_ALIAS.get(k.lower()) or k
            pairs[field] = v
        return pairs

    def _security_status(self, fields: dict, explicit: str | None) -> str:
        if explicit:
            return explicit
        if fields.get("2FA/验证方式") == "未开启":
            return "待补全2FA"
        return "正常"

    def handle(self, msg):
        text = (msg.text or "").strip()
        low = text.lower()
        if low in ("/help", "帮助", "/start"):
            return [self.reply_text(self.help_text)]
        if text.startswith("录入账号") or text.startswith("添加账号"):
            return [self._cmd_add(text[4:].strip(), msg.user_name)]
        if text.startswith("查账号"):
            return [self.reply_text(self._cmd_query(text[3:].strip()))]
        if text.startswith("账号列表"):
            return [self.reply_card(self._list_card(text[4:].strip()), text="账号列表")]
        if text.startswith("更新账号"):
            return [self._cmd_update(text[4:].strip(), msg.user_name)]
        if text.startswith("标记改密"):
            return [self._set_status(text[4:].strip(), "建议改密")]
        if text.startswith("标记停用"):
            return [self._set_status(text[4:].strip(), "已停用")]
        if text.startswith("凭证校验"):
            return [self._cmd_verify(text[4:].strip(), msg.user_name)]
        return [self.reply_text("未识别指令。\n" + self.help_text)]

    def _cmd_add(self, arg: str, user_name: str):
        pairs = self._parse_pairs(arg)
        if not pairs:
            return self.reply_text("用法：录入账号 平台=GitHub 账号=octocat 邮箱=me@x.com 分类=开发运维 2FA=未开启 密码=p@ss")
        plain_password = pairs.pop("加密凭证/密码提示", None)
        if plain_password:
            pairs["加密凭证/密码提示"] = self.crypto.encrypt(plain_password)
        explicit_status = pairs.pop("安全状态", None) or None
        pairs.setdefault("最近修改时间", date.today().isoformat())
        if "2FA/验证方式" not in pairs:
            pairs["2FA/验证方式"] = "未开启"
        pairs["安全状态"] = self._security_status(pairs, explicit_status)
        try:
            rid = self.bitable.add_record(VAULT_TABLE, pairs)
        except BitableError as e:
            return self.reply_text(f"❌ 录入失败：{e}")
        self.db.audit(user_name, self.bot_id, "vault_add", f"#{rid} 平台={pairs.get('平台/服务名称')}（凭证已加密）")
        rec = self.bitable.get_record(VAULT_TABLE, rid)
        hint = ""
        if pairs["安全状态"] == "待补全2FA":
            hint = "\n⚠️ 安全提示：该账号未开启 2FA，建议尽快补全（安全状态已标记为 待补全2FA）"
        return self.reply_card(self._record_card(rec, masked=True), text=f"✅ 账号已录入 #{rid}（凭证已加密存储）{hint}")

    # ------------------------------------------------------------ 查询
    def _cmd_query(self, kw: str) -> str:
        if not kw:
            return "用法：查账号 <关键词>"
        rows = self.bitable.find_records(VAULT_TABLE, keyword=kw)
        if not rows:
            return f"未找到与「{kw}」相关的账号记录。"
        lines = [f"🔍 检索到 {len(rows)} 条账号（敏感字段已脱敏）："]
        for r in rows:
            f = r["fields"]
            lines.append(
                f"  #{r['id']} {f.get('平台/服务名称')}｜账号 {mask_account(f.get('账号/用户名', ''))}"
                f"｜邮箱 {mask_email(f.get('绑定邮箱', ''))}｜[{f.get('安全状态')}]"
            )
            sec = f.get("加密凭证/密码提示")
            if sec:
                lines.append(f"      凭证：{mask_token(sec)}（已加密）")
            if f.get("2FA/验证方式") == "未开启":
                lines.append("      ⚠️ 待补全2FA：建议开启验证器 App(TOTP)")
        return "\n".join(lines)

    def _cmd_list(self, category: str) -> str:
        rows = self.bitable.list_records(VAULT_TABLE)
        if category:
            rows = [r for r in rows if r["fields"].get("分类标签") == category]
        if not rows:
            return "暂无账号记录。"
        lines = [f"🗂️ 账号台账（{len(rows)} 条）{'· 分类 ' + category if category else ''}："]
        for r in rows:
            f = r["fields"]
            lines.append(f"  #{r['id']} {f.get('平台/服务名称')} [{f.get('分类标签', '-')}] [{f.get('安全状态')}] 2FA:{f.get('2FA/验证方式', '-')}")
        return "\n".join(lines)

    # ------------------------------------------------------------ 更新
    def _cmd_update(self, arg: str, user_name: str):
        parts = arg.split(None, 1)
        if not parts:
            return self.reply_text("用法：更新账号 <id> 字段=值 ...")
        rid = int(parts[0]) if parts[0].isdigit() else None
        if rid is None:
            return self.reply_text("用法：更新账号 <id> 字段=值 ...")
        pairs = self._parse_pairs(parts[1] if len(parts) > 1 else "")
        if "加密凭证/密码提示" in pairs:
            pairs["加密凭证/密码提示"] = self.crypto.encrypt(pairs["加密凭证/密码提示"])
        pairs["最近修改时间"] = date.today().isoformat()
        try:
            self.bitable.update_record(VAULT_TABLE, rid, pairs)
        except BitableError as e:
            return self.reply_text(f"❌ 更新失败：{e}")
        rec = self.bitable.get_record(VAULT_TABLE, rid)
        self.db.audit(user_name, self.bot_id, "vault_update", f"#{rid} 字段：{','.join(pairs)}（凭证不落日志明文）")
        return self.reply_card(self._record_card(rec, masked=True), text=f"✅ 已更新 #{rid}")

    def _set_status(self, arg: str, status: str) -> list:
        rid = int(arg.strip()) if arg.strip().isdigit() else None
        if rid is None:
            return [self.reply_text(f"用法：{ '标记改密' if status=='建议改密' else '标记停用' } <id>")]
        try:
            self.bitable.update_record(VAULT_TABLE, rid, {"安全状态": status, "最近修改时间": date.today().isoformat()})
        except BitableError as e:
            return [self.reply_text(f"❌ {e}")]
        rec = self.bitable.get_record(VAULT_TABLE, rid)
        return [self.reply_text(f"✅ {rec['fields']['平台/服务名称']} 安全状态 → {status}")]

    # ------------------------------------------------------------ 凭证校验（不回显明文）
    def _cmd_verify(self, arg: str, user_name: str):
        parts = arg.split(None, 1)
        if len(parts) < 2 or not parts[0].isdigit():
            return self.reply_text("用法：凭证校验 <id> <待校验内容>")
        rec = self.bitable.get_record(VAULT_TABLE, int(parts[0]))
        if not rec:
            return self.reply_text("记录不存在。")
        enc = rec["fields"].get("加密凭证/密码提示", "")
        if not CryptoBox.is_encrypted(enc):
            return self.reply_text("该记录凭证为提示性质（未加密存储），无法校验。")
        try:
            plain = self.crypto.decrypt(enc)
        except CryptoError as e:
            return self.reply_text(f"解密失败：{e}")
        ok = plain == parts[1].strip()
        self.db.audit(user_name, self.bot_id, "vault_verify", f"#{rec['id']} 校验结果={'匹配' if ok else '不匹配'}（内容不落日志）")
        return self.reply_text("✅ 校验通过：凭证匹配。" if ok else "❌ 校验失败：凭证不匹配。")

    # ------------------------------------------------------------ 卡片
    def _list_card(self, category: str = "", only_risk: bool = False) -> dict:
        rows = self.bitable.list_records(VAULT_TABLE)
        if category:
            rows = [r for r in rows if r["fields"].get("分类标签") == category]
        if only_risk:
            rows = [r for r in rows if r["fields"].get("安全状态") in ("待补全2FA", "建议改密")]
        if not rows:
            cb = CardBuilder("🔐 账号台账", "green" if only_risk else "grey")
            cb.markdown("没有需要处理的账号。" if only_risk else "暂无账号记录。")
            if not only_risk:
                cb.markdown("用「录入账号 平台=GitHub 账号=xxx」添加。")
            return cb.build()

        risky = [r for r in rows if r["fields"].get("安全状态") in ("待补全2FA", "建议改密")]
        disabled = [r for r in rows if r["fields"].get("安全状态") == "已停用"]
        active = [r for r in rows if r["fields"].get("安全状态") != "已停用"]
        template = "orange" if risky else "green"

        cb = CardBuilder(f"🔐 账号台账 · {len(active)} 个在用"
                         + (f"（分类：{category}）" if category else ""), template)
        cb.fields([
            ("在用账号", f"**{len(active)}** 个"),
            ("需处理", f"**{len(risky)}** 个"),
        ], columns=2)
        cb.divider()

        show = rows[:14]
        cb.table(
            ["平台", "账号", "2FA", "状态"],
            [[f.get("平台/服务名称", "-"),
              mask_account(f.get("账号/用户名", "")),
              "✅" if f.get("2FA/验证方式") not in ("未开启", "", None) else "❌",
              f.get("安全状态", "-")]
             for f in (r["fields"] for r in show)],
            aligns=["left", "left", "center", "left"],
        )
        if len(rows) > len(show):
            cb.markdown(f"*（表格仅列前 {len(show)} 个，共 {len(rows)} 个）*")

        if risky:
            cb.collapsible(
                f"⚠️ 需要处理（{len(risky)} 个）",
                [f"- {r['fields'].get('平台/服务名称')}：{r['fields'].get('安全状态')}"
                 + ("（未开 2FA）" if r["fields"].get("2FA/验证方式") == "未开启" else "")
                 for r in risky],
            )
        if disabled:
            cb.collapsible(
                f"已停用（{len(disabled)} 个）",
                [f"- {r['fields'].get('平台/服务名称')}（{r['fields'].get('最近修改时间', '-')}）"
                 for r in disabled],
            )

        if not only_risk and (risky or disabled):
            cb.button("⚠️ 只看需处理", {"action": "vault_filter_risk"}, "default")
        cb.note("账号与邮箱已脱敏展示；凭证以 ENC:v1 密文存储，聊天与日志均不回显明文")
        return cb.build()

    def _record_card(self, rec: dict, masked: bool = True) -> dict:
        f = rec["fields"]
        status = f.get("安全状态", "正常")
        template = {"正常": "green", "建议改密": "orange", "待补全2FA": "yellow", "已停用": "grey"}.get(status, "blue")
        cb = CardBuilder(f"🔑 {f.get('平台/服务名称')}", template)
        cb.fields([
            ("安全状态", f"**{status}**"),
            ("分类标签", f.get("分类标签", "-")),
            ("账号/用户名", mask_account(f.get("账号/用户名", "")) if masked else f.get("账号/用户名", "-")),
            ("2FA/验证方式", f.get("2FA/验证方式", "-")),
            ("绑定邮箱", mask_email(f.get("绑定邮箱", "")) if masked else f.get("绑定邮箱", "-")),
            ("最近修改", f.get("最近修改时间", "-")),
        ], columns=2)
        if f.get("登录地址"):
            cb.kv_line("登录地址", mask_url(f["登录地址"]) if masked else f["登录地址"])
        sec = f.get("加密凭证/密码提示", "")
        cb.kv_line("加密凭证", mask_token(sec) if sec else "-")
        if f.get("备注"):
            cb.divider()
            cb.markdown(f"**备注**\n{truncate(f['备注'], 40)}")
        if status == "待补全2FA":
            cb.markdown("⚠️ **安全提示**：该账号未开启 2FA，建议尽快绑定验证器 App。")
        if status == "建议改密":
            cb.markdown("⚠️ **安全提示**：该账号存在泄露风险或长期未改密，建议尽快更换密码。")
        if status not in ("已停用",):
            cb.buttons([
                ("标记改密", {"action": "vault_mark_renew", "record_id": rec["id"]}, "default"),
                ("标记停用", {"action": "vault_mark_disabled", "record_id": rec["id"]}, "danger"),
            ])
        cb.note(f"记录 #{rec['id']} ｜ 凭证以 ENC:v1 密文存储，聊天与日志不回显明文")
        return cb.build()

    # ------------------------------------------------------------ 卡片回调
    def handle_callback(self, cb: dict, user_name: str = "用户") -> list:
        action = cb.get("action")
        if action == "vault_filter_risk":
            return [self.reply_card(self._list_card(only_risk=True), text="只看需处理")]
        rid = self.bitable.parse_id(cb.get("record_id"))
        if not rid:
            return [self.reply_text("回调缺少记录 ID")]
        status = {"vault_mark_renew": "建议改密", "vault_mark_disabled": "已停用"}.get(action)
        if not status:
            return [self.reply_text(f"未知卡片动作：{action}")]
        try:
            self.bitable.update_record(VAULT_TABLE, rid, {
                "安全状态": status, "最近修改时间": date.today().isoformat()})
        except BitableError as e:
            return [self.reply_text(f"❌ {e}")]
        rec = self.bitable.get_record(VAULT_TABLE, rid)
        self.db.audit(user_name, self.bot_id, "vault_callback", f"#{rid} 状态→{status}")
        return [self.reply_card(self._record_card(rec), text=f"安全状态已更新为 {status}")]

    def masked_record_view(self, rec: dict) -> dict:
        """Web 控制台用：返回脱敏后的字段视图。"""
        from core.crypto import masked_view

        return masked_view(rec["fields"], SENSITIVE_KEYS)
