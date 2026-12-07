"""集中式路由表：一条消息该交给哪个模块处理。

这是 allbot 架构的核心。所有模块的触发规则写在这**一个文件**里，
加模块、改规则只动这里，不用翻 30 个机器人文件。

路由模式
--------
- single  只给一个模块（独占指令，命中即止）
- merge   多个模块都跑，回复拼在一起（同一平台内多个模块都认的指令）
- capture 捕获型：命中即整段交给该模块，模块自己解析后续参数

为什么要 merge
--------------
原先 30 个模块各自 handle()，靠 startswith 匹配，存在多组重名：

    /status  -> tg-restricted-relay + tg-infra-watch
    /list    -> tg-omni-collector + tg-release-watch
    /stats   -> 3 个模块
    /help    -> 3 个模块
    提醒     -> wx-life-cron + wx-social-crm
    打卡     -> wx-habit-coach + wx-life-cron
    清单     -> wx-life-cron + wx-shopping-list
    完成     -> wx-vehicle-keeper + wx-work-copilot

在 allbot 下这些会变成「同一个机器人抢指令」。有的是该合并（/status 拼起来
更有用），有的是该靠参数区分（「提醒 每天健身」vs「提醒 生日」）。
本表用 merge + 参数判定来表达，而不是简单地加前缀。
"""
import re

# 路由模式常量
SINGLE = "single"    # 命中即止
MERGE = "merge"      # 多个模块都跑
CAPTURE = "capture"  # 捕获整段文本


class Rule:
    """一条路由规则。

    patterns    匹配用的正则（对归一化后的文本做 search）
    targets     目标模块 bot_id 列表
    mode        single / merge / capture
    platform    限定平台；None 表示不限（通用模块）
    priority    数值越大越先匹配；同优先级按声明顺序
    guard       可选 callable(text, bot_id) -> bool，用于二次判定
    strip       capture 模式下交给模块前要剥掉的前缀（正则）
    common      merge 模式下的「共同触发词」：只有包含其中任一词的文本，
                才会让全部目标模块参与。避免出现「一个模块说未识别」的混合回复。
    """

    __slots__ = ("patterns", "targets", "mode", "platform", "priority", "guard", "strip", "common")

    def __init__(self, patterns, targets, mode=SINGLE, platform=None,
                 priority=0, guard=None, strip=None, common=None):
        self.patterns = [p if hasattr(p, "search") else re.compile(p) for p in patterns]
        self.targets = targets if isinstance(targets, (list, tuple)) else [targets]
        self.mode = mode
        self.platform = platform
        self.priority = priority
        self.guard = guard
        self.strip = re.compile(strip) if isinstance(strip, str) else strip
        self.common = [str(c) for c in (common or [])]

    def match(self, text: str) -> bool:
        return any(p.search(text) for p in self.patterns)

    def applies_to(self, platform: str) -> bool:
        return self.platform is None or self.platform == platform


# ---------------------------------------------------------------- 工具谓词
def _has_amount(text: str) -> bool:
    """文本里是否含金额（含中文数字）。用于区分「提醒」与「记一笔」。"""
    return bool(re.search(r"\d+(?:\.\d+)?\s*(?:块钱|块|元|毛|角)?", text)) or bool(
        re.search(r"[零一二两三四五六七八九十百千]{1,6}\s*(?:块|元)", text)
    )


def _is_周期提醒(text: str) -> bool:
    """是否是周期提醒（每天/每周/每月），用于区分 wx-life-cron 与 wx-social-crm。"""
    return bool(re.match(r"^(每天|每周[一二三四五六日天]|每月\d{1,2}号?)\s", text))


def _is_生日提醒(text: str) -> bool:
    """是否是好友生日类提醒（提到生日/好友）。"""
    return bool(re.search(r"生日|好友|借还|借出|归还", text))


def _is_习惯打卡(text: str) -> bool:
    """是否是习惯打卡（提到习惯/连续/周目标）。"""
    return bool(re.search(r"习惯|连续|周目标|连击", text))


def _is_待办完成(text: str) -> bool:
    """是否是工作待办的完成/取消。"""
    return bool(re.search(r"待办|简报|工作|任务", text))


def _is_车辆完成(text: str) -> bool:
    """是否是车辆/证件类事项的完成。"""
    return bool(re.search(r"车辆|证件|保养|保险|年检|驾照|护照", text))


def _is_购物清单(text: str) -> bool:
    """是否是购物清单（提到清单且不是提醒清单）。"""
    return bool(re.search(r"清单", text)) and not bool(re.search(r"提醒|打卡", text))


# ---------------------------------------------------------------- 路由表
# 优先级约定：
#   100+  明确的功能性指令（订阅、监控、合同、域名……）
#   50-99 通用动作（帮助、搜索）
#   0-49  有歧义的关键词，靠 guard 区分
#   -1    兜底

ROUTES: list[Rule] = [
    # ============================================================ 通用（不限平台）
    Rule([r"^/?help$", r"^帮助$", r"^功能清单$", r"^/?h$"],
         ["core-help-center"], SINGLE, None, 50),
    Rule([r"^搜\s", r"^搜索\s", r"^/?search\s", r"^/?s\s"],
         ["core-omni-search"], SINGLE, None, 50),
    Rule([r"^/?search_stats$", r"^搜索统计$"],
         ["core-omni-search"], SINGLE, None, 50),

    # ============================================================ Telegram
    # 转发器：队列类指令独占（/status 除外，那个要聚合两个模块）
    Rule([r"^/?pause", r"^/?resume", r"^/?retry_failed",
          r"^/?recover", r"^/?clear", r"^/?run", r"^处理", r"^预览", r"^入队",
          r"^本地入队", r"^下载", r"^断点恢复", r"^重试失败", r"^暂停$", r"^恢复$", r"^清空队列$"],
         ["tg-restricted-relay"], SINGLE, "telegram", 100),
    # 「队列状态」只有转发器认，单独处理（不走聚合）
    Rule([r"^队列状态$"],
         ["tg-restricted-relay"], SINGLE, "telegram", 99),
    # 状态聚合：队列状态 + 主机状态（原本两个模块都认 /status）
    # common 限定：只有「状态」「/status」这类两边都认的表达才聚合。
    Rule([r"^/?status", r"^状态$"],
         ["tg-restricted-relay", "tg-infra-watch"], MERGE, "telegram", 95,
         common=["状态", "/status"]),
    # 基础设施：心跳/告警/静默
    Rule([r"^心跳", r"^/?heartbeat", r"^告警", r"^/?alert", r"^静默"],
         ["tg-infra-watch"], SINGLE, "telegram", 100),
    # 订阅与退订：TG 的 RSS
    Rule([r"^订阅\s", r"^/?subscribe", r"^退订", r"^/?unsubscribe", r"^抓取$", r"^/?fetch$"],
         ["tg-rss-monitor"], SINGLE, "telegram", 100),
    Rule([r"^订阅列表$", r"^/?feeds$"],
         ["tg-rss-monitor"], SINGLE, "telegram", 100),
    # 关键词雷达
    Rule([r"^关键词", r"^雷达", r"^/?radar"],
         ["tg-keyword-radar"], SINGLE, "telegram", 100),
    # 版本监控
    Rule([r"^监控", r"^/?watch", r"^检查更新", r"^/?watch_check"],
         ["tg-release-watch"], SINGLE, "telegram", 100),
    # 链接工具箱
    Rule([r"^清洗", r"^提取", r"^短链", r"^展开", r"^链接统计", r"^/?links?"],
         ["tg-link-toolbox"], SINGLE, "telegram", 100),
    # 媒体索引
    Rule([r"^索引", r"^重复文件", r"^大文件", r"^/?dupes", r"^/?large"],
         ["tg-media-indexer"], SINGLE, "telegram", 100),
    # 报名接龙
    Rule([r"^发起", r"^报名", r"^取消报名", r"^名单", r"^活动列表", r"^结束",
          r"^/?create", r"^/?signup", r"^/?cancel", r"^/?roster", r"^/?events", r"^/?close"],
         ["tg-form-collector"], SINGLE, "telegram", 100),
    # 收藏（TG 收集器）
    Rule([r"^收藏", r"^最近收藏", r"^/?collect", r"^/?list$", r"^/?stats$"],
         ["tg-omni-collector"], SINGLE, "telegram", 90),
    # 深度检索
    Rule([r"^/?s\s", r"^/?search\s", r"^搜索\s", r"^/?tags", r"^标签列表"],
         ["tg-deep-search"], SINGLE, "telegram", 90),

    # ============================================================ 微信
    # 记账（口语化金额由模块内部处理）
    Rule([r"^记一笔", r"^收入", r"^账单", r"^往来", r"^报表", r"^/?report", r"^AA", r"^aa"],
         ["wx-quick-ledger"], SINGLE, "wechat", 100),
    # 工作待办
    Rule([r"^待办列表", r"^/?todo", r"^简报", r"^/?brief", r"^清空已完成"],
         ["wx-work-copilot"], SINGLE, "wechat", 100),
    # 好友档案
    Rule([r"^好友", r"^添加好友", r"^借出", r"^归还", r"^备忘", r"^查好友"],
         ["wx-social-crm"], SINGLE, "wechat", 100),
    # 群聊摘要
    Rule([r"^摘要"],
         ["wx-group-radar"], SINGLE, "wechat", 100),
    # 文件秘书
    Rule([r"^归档", r"^文件列表", r"^检索", r"^归档规则"],
         ["wx-file-secretary"], SINGLE, "wechat", 100),
    # 习惯教练
    Rule([r"^习惯"],
         ["wx-habit-coach"], SINGLE, "wechat", 100),
    # 预算守门员
    Rule([r"^预算"],
         ["wx-budget-guard"], SINGLE, "wechat", 100),
    # 订阅管家
    Rule([r"^订阅", r"^退订", r"^即将到期", r"^/?subs?"],
         ["wx-subscription-keeper"], SINGLE, "wechat", 100),
    # 车辆证件
    Rule([r"^车辆", r"^证件"],
         ["wx-vehicle-keeper"], SINGLE, "wechat", 100),
    # 菜谱本
    Rule([r"^菜谱", r"^今天吃什么", r"^吃什么", r"^做了", r"^/?eat"],
         ["wx-recipe-book"], SINGLE, "wechat", 100),
    # 购物清单
    Rule([r"^清单", r"^加\s", r"^买\s", r"^删清单", r"^删除清单", r"^清空", r"^/?lists?"],
         ["wx-shopping-list"], SINGLE, "wechat", 100),

    # ---- 有歧义的关键词：用 guard 区分 ----
    # 「打卡」：习惯教练 vs 生活提醒
    Rule([r"^打卡"], ["wx-habit-coach"], SINGLE, "wechat", 20,
         guard=lambda t, b: _is_习惯打卡(t) or not _is_周期提醒(t)),
    Rule([r"^打卡"], ["wx-life-cron"], SINGLE, "wechat", 19,
         guard=lambda t, b: _is_周期提醒(t)),
    # 「提醒」：生活提醒 vs 好友生日提醒
    Rule([r"^提醒"], ["wx-social-crm"], SINGLE, "wechat", 20,
         guard=lambda t, b: _is_生日提醒(t)),
    Rule([r"^提醒"], ["wx-life-cron"], SINGLE, "wechat", 19,
         guard=lambda t, b: not _is_生日提醒(t)),
    # 「清单」：生活提醒清单 vs 购物清单
    Rule([r"^清单"], ["wx-life-cron"], SINGLE, "wechat", 20,
         guard=lambda t, b: not _is_购物清单(t)),
    # 「完成」：车辆事项 vs 工作待办
    Rule([r"^完成"], ["wx-vehicle-keeper"], SINGLE, "wechat", 20,
         guard=lambda t, b: _is_车辆完成(t)),
    Rule([r"^完成"], ["wx-work-copilot"], SINGLE, "wechat", 19,
         guard=lambda t, b: _is_待办完成(t)),
    # 「到期」：车辆证件
    Rule([r"^到期"], ["wx-vehicle-keeper"], SINGLE, "wechat", 100),

    # ============================================================ 飞书
    Rule([r"^录入域名", r"^添加域名", r"^域名", r"^巡检(?!周报)", r"^标记续费", r"^确认续费", r"^/?inspect"],
         ["feishu-domain-guard"], SINGLE, "feishu", 100),
    Rule([r"^录入账号", r"^添加账号", r"^账号", r"^查账号", r"^凭证校验", r"^标记改密", r"^标记停用", r"^更新账号"],
         ["feishu-vault-sync"], SINGLE, "feishu", 100),
    Rule([r"^录入合同", r"^合同", r"^续签"],
         ["feishu-contract-guard"], SINGLE, "feishu", 100),
    Rule([r"^录入设备", r"^设备", r"^保修预警", r"^领用", r"^归还", r"^报修", r"^报废"],
         ["feishu-asset-ledger"], SINGLE, "feishu", 100),
    Rule([r"^排班", r"^今日值班", r"^今天谁值班", r"^下周值班", r"^下周谁值班", r"^换班"],
         ["feishu-oncall-roster"], SINGLE, "feishu", 100),
    Rule([r"^巡检周报", r"^表格统计", r"^/?report", r"^/?stats"],
         ["feishu-bitable-reporter"], SINGLE, "feishu", 101),
]


def routes_for(platform: str) -> list[Rule]:
    """取某平台适用的规则，按优先级降序（同级保持声明顺序）。"""
    applicable = [r for r in ROUTES if r.applies_to(platform)]
    return sorted(applicable, key=lambda r: -r.priority)
