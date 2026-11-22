"""统一运行时上下文：装配数据库 + 总线 + 14 个机器人 + 调度器。

start.py 与 apps/web-console/server.py 共用，保证 Web 控制台与 CLI
看到同一份数据与状态。
"""
import bootstrap  # noqa: F401  sys.path + .env
from dataclasses import dataclass, field

from core.bus import MessageBus
from core.config import env_float, env_int, env_str
from core.db import Database
from core.queue import RelayQueue
from core.scheduler import Scheduler

from bots.feishu.bitable import BitableEngine
from bots.feishu.feishu_bitable_reporter import FeishuBitableReporter
from bots.feishu.feishu_domain_guard import FeishuDomainGuard
from bots.feishu.feishu_vault_sync import FeishuVaultSync
from bots.telegram.tg_deep_search import TgDeepSearch
from bots.telegram.tg_infra_watch import TgInfraWatch
from bots.telegram.tg_omni_collector import TgOmniCollector
from bots.telegram.tg_restricted_relay import TgRestrictedRelay
from bots.telegram.tg_rss_monitor import TgRssMonitor
from bots.wechat.wx_file_secretary import WxFileSecretary
from bots.wechat.wx_group_radar import WxGroupRadar
from bots.wechat.wx_life_cron import WxLifeCron
from bots.wechat.wx_quick_ledger import WxQuickLedger
from bots.wechat.wx_social_crm import WxSocialCrm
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

    relay = reg(TgRestrictedRelay(db, bus, {
        "interval_sec": cfg.get("interval_sec", env_float("TG_FORWARD_INTERVAL_SEC", 0.3)),
        "max_retries": cfg.get("max_retries", env_int("TG_FORWARD_MAX_RETRIES", 3)),
        "backoff_base": cfg.get("backoff_base", env_float("TG_FORWARD_BACKOFF_BASE_SEC", 30.0)),
    }))
    reg(TgOmniCollector(db, bus))
    reg(TgDeepSearch(db, bus))
    rss = reg(TgRssMonitor(db, bus))
    reg(TgInfraWatch(db, bus))
    reg(FeishuDomainGuard(db, bus))
    reg(FeishuVaultSync(db, bus))
    reg(FeishuBitableReporter(db, bus))
    reg(WxWorkCopilot(db, bus))
    reg(WxSocialCrm(db, bus))
    reg(WxGroupRadar(db, bus))
    reg(WxQuickLedger(db, bus))
    reg(WxFileSecretary(db, bus))
    reg(WxLifeCron(db, bus))

    # 演示 RSS 源（离线可抓取）
    rss.register_mock_feed("https://example.com/ops-feed.xml", DEMO_MOCK_FEED)

    scheduler = Scheduler(db)
    scheduler.register("wx_morning_brief", "每天 09:00 早间工作简报", lambda now=None: bus.run_scheduled("wx-work-copilot", now))
    scheduler.register("wx_evening_brief", "每天 18:00 晚间工作简报", lambda now=None: bus.run_scheduled("wx-work-copilot", now))
    scheduler.register("wx_crm_daily_reminder", "每天 10:00 好友临期提醒", lambda now=None: bus.run_scheduled("wx-social-crm", now))
    scheduler.register("wx_life_daily_digest", "每天 08:30 生活提醒汇总", lambda now=None: bus.run_scheduled("wx-life-cron", now))
    scheduler.register("rss_fetch", f"每 {rss.fetch_interval_min} 分钟抓取订阅源", lambda now=None: bus.run_scheduled("tg-rss-monitor", now))
    scheduler.register("infra_stale_check", "心跳超龄巡检", lambda now=None: bus.run_scheduled("tg-infra-watch", now))
    scheduler.register("domain_daily_inspect", "每日域名临期巡检推送", lambda now=None: bus.run_scheduled("feishu-domain-guard", now))
    scheduler.register("bitable_weekly_report", "每周一台账巡检周报", lambda now=None: bus.run_scheduled("feishu-bitable-reporter", now))

    return Runtime(db=db, bus=bus, bots=bots, scheduler=scheduler,
                   relay_queue=relay.queue, bitable=BitableEngine(db), cfg=cfg)
