"""统一路由层：把一条消息分发到具体的功能模块。

allbot 架构的中间层。上游是 allbot 入口（每平台一个），下游是 30 个功能模块。

职责
----
1. 按平台过滤候选模块（Telegram 的消息不会路由到微信模块）
2. 按 bots/routes.py 的路由表匹配规则
3. 处理 single / merge / capture 三种模式
4. 尊重模块开关与「独立 token 自动脱离 allbot」的规则
5. 都匹配不上时走兜底

设计上刻意保持「无状态 + 可注入」：路由器不持有数据库连接，只从 bus 拿模块，
这样测试可以直接构造一个假 bus 来验证路由结果。
"""
import re

from .bus import Incoming, Outbound
from .utils import strip_mention


class RouteResult:
    """一次路由的结果。

    bot_ids   命中的模块（single 时 1 个，merge 时多个，兜底时为 default）
    mode      命中的路由模式
    rule      命中的规则（可能是 None，表示走了兜底）
    matched   是否有规则命中
    """

    __slots__ = ("bot_ids", "mode", "rule", "matched", "text")

    def __init__(self, bot_ids, mode="single", rule=None, matched=True, text=""):
        self.bot_ids = list(bot_ids)
        self.mode = mode
        self.rule = rule
        self.matched = matched
        self.text = text

    def __repr__(self):  # pragma: no cover - 调试用
        return (f"RouteResult(bot_ids={self.bot_ids}, mode={self.mode!r}, "
                f"matched={self.matched})")


class Dispatcher:
    """消息路由器。

    router = Dispatcher(bus, enabled_getter=None, default_per_platform=None)
    result = router.route("telegram", "/status")
    replies = router.dispatch("telegram", "/status", user_name="张三")
    """

    def __init__(self, bus, enabled_getter=None, routes=None, default_per_platform=None):
        """
        bus            消息总线（提供 bots 字典与 send 能力）
        enabled_getter 可调用：bot_id -> bool，判断模块是否参与路由
                       默认全部启用
        routes        路由表；默认用 bots.routes.ROUTES
        default_per_platform  兜底模块：{platform: bot_id}
        """
        self.bus = bus
        self.enabled_getter = enabled_getter or (lambda bot_id: True)
        if routes is None:
            from bots.routes import ROUTES
            routes = ROUTES
        self.routes = list(routes)
        self.default_per_platform = default_per_platform or {}

    # ---------------------------------------------------------------- 候选模块
    def candidates(self, platform: str) -> list:
        """该平台下参与路由的模块（已剔除关闭的与独立身份的）。

        - 关闭的模块不参与路由，但控制台仍可单独测
        - 单独配了 token 的模块脱离 allbot，不参与路由
        """
        out = []
        for bot in self.bus.bots.values():
            if bot.platform != platform:
                continue
            if bot.platform == "core":
                continue  # 通用模块由路由表显式指定
            if not self.enabled_getter(bot.bot_id):
                continue
            out.append(bot)
        return out

    # ---------------------------------------------------------------- 路由
    def route(self, platform: str, text: str) -> RouteResult:
        """把文本路由到一个或多个模块。"""
        raw = (text or "").strip()
        cleaned = strip_mention(raw)

        # 归一化：去掉 @ 提及与空白，便于匹配
        norm = cleaned.strip()
        low = norm.lower()

        from bots.routes import routes_for

        for rule in routes_for(platform):
            if not rule.match(norm) and not rule.match(low):
                continue
            targets = self._filter_targets(rule.targets)
            if not targets:
                continue
            # guard 二次判定：同一关键词由不同模块认时用它区分
            if rule.guard is not None:
                ok = False
                for bot_id in targets:
                    try:
                        if rule.guard(norm, bot_id):
                            ok = True
                            break
                    except Exception:  # noqa: BLE001 - guard 异常不应中断路由
                        continue
                if not ok:
                    continue
            # 聚合模式下，每个目标模块都必须能处理这条消息。
            # 否则会出现「一半模块说未识别指令」的尴尬回复——
            # 例如中文「状态」只有基础设施哨兵认，转发器只认「队列状态」，
            # 聚合两者时转发器就会回「未识别指令」。
            if rule.mode == "merge":
                # common 约束：文本必须包含共同触发词，否则不走聚合
                if rule.common:
                    low_txt = norm.lower()
                    if not any(c.lower() in low_txt for c in rule.common):
                        continue
                usable = [b for b in targets if self._can_handle(b, norm)]
                if not usable:
                    continue
                targets = usable
            return RouteResult(targets, rule.mode, rule, True, norm)

        # 兜底
        default = self.default_per_platform.get(platform)
        if default and self.enabled_getter(default):
            return RouteResult([default], "single", None, False, norm)
        return RouteResult([], "single", None, False, norm)

    def _filter_targets(self, targets: list[str]) -> list[str]:
        """剔除未注册或已关闭的模块。"""
        return [t for t in targets
                if t in self.bus.bots and self.enabled_getter(t)]

    def _can_handle(self, bot_id: str, text: str) -> bool:
        """判断模块能否处理这条消息（用于聚合模式筛除不认的模块）。

        做法是**声明式**：模块在类属性 handles_ 里列出自己认的触发词，
        路由层据此判断。这样做有两个好处：
        1. 不实际调用模块 —— 探测会有副作用（记账模块探测一次就真记一笔）
        2. 关键词只有一份（在模块自己身上），不会与路由表漂移

        匹配规则：触发词以「/」开头（命令）要求文本以它开头；
        其余按「包含」匹配。这样「队列状态」既能被声明了「状态」的模块
        命中，也能被声明了「队列状态」的模块命中。

        模块没声明 handles_ 时一律视为「能处理」，宁可多一条「未识别」
        也不要把功能筛掉。
        """
        bot = self.bus.bots.get(bot_id)
        if bot is None:
            return False
        keywords = getattr(bot, "handles_", None)
        if not keywords:
            return True
        low = (text or "").lower()
        for k in keywords:
            k = str(k)
            if k.startswith("/"):
                if low.startswith(k.lower()):
                    return True
            elif k.lower() in low:
                return True
        return False

    # ---------------------------------------------------------------- 执行
    def dispatch(self, platform: str, text: str, user_name: str = "用户",
                 chat_id: str = "allbot", attachments: list | None = None) -> list[Outbound]:
        """路由并执行，返回全部回复。

        merge 模式下多个模块都会执行，回复按路由顺序拼接。
        """
        result = self.route(platform, text)
        if not result.bot_ids:
            return [self._fallback(platform)]

        replies: list[Outbound] = []
        for bot_id in result.bot_ids:
            bot = self.bus.bots.get(bot_id)
            if not bot:
                continue
            msg = Incoming(
                platform=platform,
                chat_id=chat_id,
                user_id="allbot",
                user_name=user_name,
                text=result.text,
                attachments=attachments or [],
            )
            try:
                out = bot.handle(msg)
            except Exception as e:  # noqa: BLE001 - 单模块失败不应拖垮整个入口
                out = [Outbound(
                    kind="text",
                    text=f"⚠️ {getattr(bot, 'name', bot_id)} 处理出错：{type(e).__name__}",
                    meta={"error": True, "bot_id": bot_id},
                )]
            # 标记来源模块：allbot 是聚合入口，前端与回调都需要知道这条回复是谁给的
            for r in _flatten(out):
                r.meta.setdefault("bot_id", bot_id)
                r.meta.setdefault("bot_name", getattr(bot, "name", bot_id))
            replies.extend(_flatten(out))

        if result.mode == "merge" and len(replies) > 1:
            replies = self._merge_replies(result.bot_ids, replies)
        return replies

    def _merge_replies(self, bot_ids: list[str], replies: list[Outbound]) -> list[Outbound]:
        """聚合模式：把多个模块的回复合成一条消息 + 一张合并后的键盘。

        为什么不能简单拼接：两个模块各自返回带键盘的消息时，用户会看到
        两条独立消息，像是两个机器人在抢话。聚合后应该是一条消息说明
        「状态包含两部分」，下面挂一张合并了所有按钮的键盘。

        合并规则：
        - 所有纯文本按模块顺序拼接
        - 所有内联键盘的行纵向合并（保留各自的行结构）
        - 卡片（飞书）无法合并，逐条保留
        """
        texts: list[str] = []
        kb_rows: list[list] = []
        cards: list[Outbound] = []
        for r in replies:
            if r.kind == "text" and r.text:
                texts.append(r.text)
            elif r.kind == "keyboard" and r.keyboard:
                if r.text:
                    texts.append(r.text)
                for row in r.keyboard.get("inline_keyboard", []):
                    if row:
                        kb_rows.append(list(row))
            else:
                cards.append(r)

        if not texts and not cards:
            return []

        merged = Outbound(
            kind="keyboard" if kb_rows else "text",
            text="\n\n".join(texts),
            keyboard={"inline_keyboard": kb_rows} if kb_rows else None,
            meta={
                "merged_from": bot_ids,
                "merged_names": " ｜ ".join(
                    self.bus.bots[b].name for b in bot_ids if b in self.bus.bots),
                # 聚合后不再是单一模块，bot_id 记为 allbot，
                # 但要保留 bot_ids 让前端与回调知道涉及哪些模块
                "bot_id": f"allbot-{bot_ids[0]}" if bot_ids else "",
                "bot_ids": list(bot_ids),
                "merged": True,
            },
        )
        return [merged] + cards

    def _fallback(self, platform: str) -> Outbound:
        """没有任何模块命中时的兜底回复。"""
        label = {"telegram": "Telegram", "wechat": "微信", "feishu": "飞书"}.get(platform, platform)
        return Outbound(
            kind="text",
            text=(f"没听懂这条消息要做什么。\n"
                  f"发送「帮助」看{label}上能做的事，或直接说具体需求"
                  f"（例如「午饭28」「域名还有多久到期」「提醒我明天交房租」）。"),
            meta={"fallback": True},
        )

    # ---------------------------------------------------------------- 查询
    def list_modules(self, platform: str) -> list[dict]:
        """列出某平台参与路由的模块（供 allbot 帮助页使用）。"""
        out = []
        for bot in self.candidates(platform):
            out.append({
                "bot_id": bot.bot_id,
                "name": bot.name,
                "description": bot.description,
                "help_text": bot.help_text,
            })
        return out


def _flatten(replies) -> list[Outbound]:
    out = []
    for r in replies or []:
        if isinstance(r, list):
            out.extend(_flatten(r))
        elif isinstance(r, Outbound):
            out.append(r)
    return out
