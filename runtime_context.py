"""统一运行时上下文：装配数据库 + 总线 + 30 个功能模块 + allbot 入口 + 调度器。

start.py 与 apps/web-console/server.py 共用，保证 Web 控制台与 CLI
看到同一份数据与状态。

allbot 架构：30 个模块是「功能」，allbot 是「入口」。每个平台一个 allbot，
对外一个身份，内部分发到具体模块。模块开关与独立 token 由 ModuleRegistry 管理。
"""
import bootstrap  # noqa: F401  sys.path + .env
from dataclasses import dataclass, field

from core.bus import MessageBus
from core.config import env_float, env_int, env_str
from core.db import Database
from core.dispatcher import Dispatcher
from core.identity import AllBot, ModuleRegistry
from core.queue import RelayQueue
from core.scheduler import Scheduler

from bots.feishu.bitable import BitableEngine
from bots.feishu.feishu_asset_ledger import FeishuAssetLedger
from bots.feishu.feishu_bitable_reporter import FeishuBitableReporter
from bots.feishu.feishu_contract_guard import FeishuContractGuard
from bots.feishu.feishu_domain_guard import FeishuDomainGuard
from bots.feishu.feishu_oncall_roster import FeishuOncallRoster
from bots.feishu.feishu_vault_sync import FeishuVaultSync
from bots.core.help_center import CoreHelpCenter
from bots.core.omni_search import CoreOmniSearch
from bots.telegram.tg_deep_search import TgDeepSearch
from bots.telegram.tg_form_collector import TgFormCollector
from bots.telegram.tg_infra_watch import TgInfraWatch
from bots.telegram.tg_keyword_radar import TgKeywordRadar
from bots.telegram.tg_link_toolbox import TgLinkToolbox
from bots.telegram.tg_media_indexer import TgMediaIndexer
from bots.telegram.tg_omni_collector import TgOmniCollector
from bots.telegram.tg_release_watch import TgReleaseWatch
from bots.telegram.tg_restricted_relay import TgRestrictedRelay
from bots.telegram.tg_rss_monitor import TgRssMonitor
from bots.wechat.wx_budget_guard import WxBudgetGuard
from bots.wechat.wx_file_secretary import WxFileSecretary
from bots.wechat.wx_group_radar import WxGroupRadar
from bots.wechat.wx_habit_coach import WxHabitCoach
from bots.wechat.wx_life_cron import WxLifeCron
from bots.wechat.wx_quick_ledger import WxQuickLedger
from bots.wechat.wx_recipe_book import WxRecipeBook
from bots.wechat.wx_shopping_list import WxShoppingList
from bots.wechat.wx_social_crm import WxSocialCrm
from bots.wechat.wx_subscription_keeper import WxSubscriptionKeeper
from bots.wechat.wx_vehicle_keeper import WxVehicleKeeper
from bots.wechat.wx_work_copilot import WxWorkCopilot

DEMO_MOCK_FEED = """<rss version="2.0"><channel><title>运维情报站（演示源）</title>
<item><guid>demo-1</guid><title>域名监控告警新版本发布 v3.2</title><link>https://example.com/monitor-v32</link>
<description>新增 FLOOD_WAIT 退避策略与 Bitable 巡检集成</description><pubDate>Thu, 19 Nov 2026 09:00:00 GMT</pubDate></item>
<item><guid>demo-2</guid><title>SQLite FTS5 中文检索实践</title><link>https://example.com/fts5-practice</link>
<description>双字切分方案在多维表格镜像场景的落地笔记</description></item>
<item><guid>demo-3</guid><title>本周例行周报</title><link>https://example.com/weekly</link>
<description>常规内容汇总</description></item>
</channel></rss>"""


@dataclass
class Runtime:
    db: Database
    bus: MessageBus
    bots: dict
    scheduler: Scheduler
    relay_queue: RelayQueue
    bitable: BitableEngine
    registry: ModuleRegistry = None
    dispatcher: Dispatcher = None
    allbots: dict = field(default_factory=dict)
    feishu_channel: object = None
    feishu_state: object = None
    bitable_error: str = ""
    telegram_channel: object = None
    telegram_state: object = None
    cfg: dict = field(default_factory=dict)


def build_runtime(db_path: str | None = None, cfg: dict | None = None) -> Runtime:
    cfg = dict(cfg or {})
    db = Database(db_path or env_str("DB_PATH", "./data/botsuite.db"))
    bus = MessageBus(db)
    bots: dict = {}

    def reg(bot):
        bus.register(bot)
        bots[bot.bot_id] = bot
        return bot

    # ---------------------------------------------------------------- Telegram（10）
    relay = reg(TgRestrictedRelay(db, bus, {
        "interval_sec": cfg.get("interval_sec", env_float("TG_FORWARD_INTERVAL_SEC", 0.3)),
        "max_retries": cfg.get("max_retries", env_int("TG_FORWARD_MAX_RETRIES", 3)),
        "backoff_base": cfg.get("backoff_base", env_float("TG_FORWARD_BACKOFF_BASE_SEC", 30.0)),
    }))
    reg(TgOmniCollector(db, bus))
    reg(TgDeepSearch(db, bus))
    rss = reg(TgRssMonitor(db, bus))
    reg(TgInfraWatch(db, bus))
    reg(TgLinkToolbox(db, bus))
    reg(TgKeywordRadar(db, bus))
    reg(TgReleaseWatch(db, bus))
    reg(TgMediaIndexer(db, bus))
    reg(TgFormCollector(db, bus))

    # ---------------------------------------------------------------- 飞书（6）
    # 引擎按模式选择：simulate 用本地仿真，openapi 用真实多维表格。
    # 两者接口完全一致，5 个台账类机器人的代码不感知差异。
    feishu_bitable, bitable_error = _build_bitable(db)
    reg(FeishuDomainGuard(db, bus, bitable=feishu_bitable))
    reg(FeishuVaultSync(db, bus, bitable=feishu_bitable))
    reg(FeishuBitableReporter(db, bus, bitable=feishu_bitable))
    reg(FeishuContractGuard(db, bus, bitable=feishu_bitable))
    reg(FeishuAssetLedger(db, bus, bitable=feishu_bitable))
    reg(FeishuOncallRoster(db, bus))

    # ---------------------------------------------------------------- 微信（12）
    reg(WxWorkCopilot(db, bus))
    reg(WxSocialCrm(db, bus))
    reg(WxGroupRadar(db, bus))
    reg(WxQuickLedger(db, bus))
    reg(WxFileSecretary(db, bus))
    reg(WxLifeCron(db, bus))
    reg(WxHabitCoach(db, bus))
    reg(WxBudgetGuard(db, bus))
    reg(WxSubscriptionKeeper(db, bus))
    reg(WxVehicleKeeper(db, bus))
    reg(WxShoppingList(db, bus))
    reg(WxRecipeBook(db, bus))

    # ---------------------------------------------------------------- 通用（2，最后注册以便汇总到全部能力）
    reg(CoreHelpCenter(db, bus))
    reg(CoreOmniSearch(db, bus))

    # ---------------------------------------------------------------- allbot（每平台一个入口）
    # 加密器用于保护模块级独立 token（不以明文落库）
    from core.crypto import CryptoBox
    from core.config import env_str as _env_str

    crypto = None
    try:
        crypto = CryptoBox(_env_str("ENCRYPTION_MASTER_KEY", "dev-default-key-please-change"))
    except Exception:  # noqa: BLE001 - 无主密钥时模块 token 不落库
        crypto = None

    registry = ModuleRegistry(list(bots.keys()), db=db, crypto=crypto)
    dispatcher = Dispatcher(
        bus,
        enabled_getter=registry.in_allbot,
        default_per_platform={p: bot_id for p, bot_id in _default_modules().items()},
    )
    allbots = {p: AllBot(bus, p, registry, dispatcher) for p in ("telegram", "wechat", "feishu")}

    # ---------------------------------------------------------------- 飞书真实通道
    # FEISHU_MODE=openapi 时用官方 SDK（lark-oapi）建立 WS 长连接。
    # 飞书后台「事件与回调 → 订阅方式」要选「使用长连接接收事件」，
    # 飞书会主动连过来，不需要公网 IP。
    feishu_channel = None
    feishu_state = None
    if env_str("FEISHU_MODE", "simulate").lower() == "openapi":
        from bots.feishu.feishu_channel import (FeishuChannelState,
                                                FeishuRealChannel)

        feishu_state = FeishuChannelState()
        feishu_channel = FeishuRealChannel(
            app_id=env_str("FEISHU_APP_ID"),
            app_secret=env_str("FEISHU_APP_SECRET"),
            allbot_getter=lambda: allbots.get("feishu"),
            state=feishu_state,
        )
        feishu_channel.start()

    # ---------------------------------------------------------------- Telegram 真实通道
    # 只有 TELEGRAM_MODE=botapi 才启动。默认 simulate 时不碰网络，
    # 保证离线环境（含 CI/测试）不会因为外部服务连不上而卡住。
    telegram_channel = None
    telegram_state = None
    if env_str("TELEGRAM_MODE", "simulate").lower() == "botapi":
        from bots.telegram.tg_channel import TgChannelState, TgRealChannel

        telegram_state = TgChannelState()
        # token 优先级：allbot 专用 token > 平台通用 token
        tg_token = env_str("TELEGRAM_ALLBOT_TOKEN") or env_str("TELEGRAM_BOT_TOKEN")
        telegram_channel = TgRealChannel(
            token=tg_token,
            allbot_getter=lambda: allbots.get("telegram"),
            state=telegram_state,
            api_base=env_str("TELEGRAM_API_BASE") or None,
        )
        telegram_channel.start()

    # 演示 RSS 源（离线可抓取）
    rss.register_mock_feed("https://example.com/ops-feed.xml", DEMO_MOCK_FEED)

    scheduler = Scheduler(db)
    # 微信
    scheduler.register("wx_morning_brief", "每天 09:00 早间工作简报", lambda now=None: bus.run_scheduled("wx-work-copilot", now))
    scheduler.register("wx_evening_brief", "每天 18:00 晚间工作简报", lambda now=None: bus.run_scheduled("wx-work-copilot", now))
    scheduler.register("wx_crm_daily_reminder", "每天 10:00 好友临期提醒", lambda now=None: bus.run_scheduled("wx-social-crm", now))
    scheduler.register("wx_life_daily_digest", "每天 08:30 生活提醒汇总", lambda now=None: bus.run_scheduled("wx-life-cron", now))
    scheduler.register("wx_habit_weekly", "每周日 20:00 习惯周报", lambda now=None: bus.run_scheduled("wx-habit-coach", now))
    scheduler.register("wx_budget_daily", "每天 21:00 预算执行检查", lambda now=None: bus.run_scheduled("wx-budget-guard", now))
    scheduler.register("wx_sub_daily", "每天 10:00 订阅到期检查", lambda now=None: bus.run_scheduled("wx-subscription-keeper", now))
    scheduler.register("wx_vehicle_monthly", "每月 1 日车辆/证件到期检查", lambda now=None: bus.run_scheduled("wx-vehicle-keeper", now))
    # Telegram
    scheduler.register("rss_fetch", f"每 {rss.fetch_interval_min} 分钟抓取订阅源", lambda now=None: bus.run_scheduled("tg-rss-monitor", now))
    scheduler.register("infra_stale_check", "心跳超龄巡检", lambda now=None: bus.run_scheduled("tg-infra-watch", now))
    scheduler.register("tg_radar_daily", "每天 09:30 关键词雷达扫描", lambda now=None: bus.run_scheduled("tg-keyword-radar", now))
    scheduler.register("tg_release_daily", "每天 10:00 仓库版本检查", lambda now=None: bus.run_scheduled("tg-release-watch", now))
    # 飞书
    scheduler.register("domain_daily_inspect", "每日域名临期巡检推送", lambda now=None: bus.run_scheduled("feishu-domain-guard", now))
    scheduler.register("bitable_weekly_report", "每周一台账巡检周报", lambda now=None: bus.run_scheduled("feishu-bitable-reporter", now))
    scheduler.register("feishu_contract_weekly", "每周一合同到期巡检", lambda now=None: bus.run_scheduled("feishu-contract-guard", now))
    scheduler.register("feishu_asset_monthly", "每月 2 日保修与资产盘点", lambda now=None: bus.run_scheduled("feishu-asset-ledger", now))
    scheduler.register("feishu_oncall_weekly", "每周一推送本周值班", lambda now=None: bus.run_scheduled("feishu-oncall-roster", now))

    return Runtime(db=db, bus=bus, bots=bots, scheduler=scheduler,
                   relay_queue=relay.queue, bitable=feishu_bitable, cfg=cfg,
                   registry=registry, dispatcher=dispatcher, allbots=allbots,
                   feishu_channel=feishu_channel, feishu_state=feishu_state,
                   bitable_error=bitable_error,
                   telegram_channel=telegram_channel, telegram_state=telegram_state)


def _default_modules() -> dict:
    """各平台的兜底模块（都不匹配时的去处）。"""
    from core.identity import DEFAULT_MODULE

    return dict(DEFAULT_MODULE)


# 飞书两张表的 ID 配置键
_TABLE_ENV = {
    "域名资产表": "FEISHU_DOMAIN_TABLE_ID",
    "账号资产表": "FEISHU_VAULT_TABLE_ID",
    "合同台账": "FEISHU_CONTRACT_TABLE_ID",
    "设备台账": "FEISHU_ASSET_TABLE_ID",
}


def _build_bitable(db):
    """按 FEISHU_MODE 构造 Bitable 引擎。

    返回 (engine, error)。openapi 模式下若初始化失败（缺 token、SDK 问题等），
    退回本地引擎并把错误带出来，保证机器人仍可用（不因配置问题整个起不来）。

    为什么失败要退回而不是抛异常：控制台必须能起来，否则用户连
    「去设置页改配置」的入口都没有，只能去改文件。
    """
    from bots.feishu.bitable import BitableEngine

    mode = env_str("FEISHU_MODE", "simulate").lower()
    if mode != "openapi":
        return BitableEngine(db), ""

    app_token = env_str("FEISHU_BITABLE_APP_TOKEN")
    if not app_token:
        return BitableEngine(db), "未配置 FEISHU_BITABLE_APP_TOKEN，已退回本地表格"

    try:
        import lark_oapi as lark

        from bots.feishu.openapi_bitable import OpenApiBitableEngine

        client = lark.Client.builder() \
            .app_id(env_str("FEISHU_APP_ID")) \
            .app_secret(env_str("FEISHU_APP_SECRET")) \
            .build()
        table_map = {}
        for name, env_key in _TABLE_ENV.items():
            tid = env_str(env_key)
            if tid:
                table_map[name] = tid

        engine = OpenApiBitableEngine(client, app_token, table_map)
        # 预热：拉一次字段定义，尽早暴露「表不存在 / 无权限」这类问题
        engine.get_table("域名资产表")
        return engine, ""
    except Exception as e:  # noqa: BLE001 - 连不上就退回本地，保证控制台可用
        return BitableEngine(db), f"连接多维表格失败，已退回本地表格：{type(e).__name__}: {e}"
