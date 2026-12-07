"""机器人操作面板定义（按钮化的单一事实来源）。

每个动作描述「按钮文案 + 参数表单 + 最终指令模板」：

    {
      "label": "记一笔",                 # 按钮显示
      "template": "记一笔 {item} {amount}元",  # 填完参数后拼成的指令
      "fields": [ {"key": "item", "label": "项目", ...} ],
      "group": "记账",                   # 面板分组
      "icon": "wallet",                  # 前端图标名
    }

fields 为空 → 点了直接发送 template；有 fields → 先弹表单再发送。

这套定义同时供三处使用：
1. Web 控制台的按钮面板（当前）
2. 未来 Telegram InlineKeyboard（每个动作 = 一个 callback_data）
3. 未来飞书交互卡片（每个动作 = 一个按钮 + 表单）

所以要改动作，只改这里。
"""


def _f(key: str, label: str, placeholder: str = "", type: str = "text",
       required: bool = True, options: list[str] | None = None, default: str | None = None,
       rows: int = 0) -> dict:
    d = {"key": key, "label": label, "placeholder": placeholder, "type": type, "required": required}
    if options:
        d["options"] = options
    if default is not None:
        d["default"] = default
    if rows:
        d["rows"] = rows
    return d


def _a(label: str, template: str, fields: list[dict] | None = None,
       group: str = "常用", icon: str = "zap", desc: str = "") -> dict:
    return {"label": label, "template": template, "fields": fields or [],
            "group": group, "icon": icon, "desc": desc}


ACTIONS: dict[str, list[dict]] = {
    # ---------------------------------------------------------------- 微信：工作与生活
    "wx-work-copilot": [
        _a("粘贴群聊提待办", "{text}", [
            _f("text", "聊天内容", "产品经理: 新版注册页 P0 紧急，明天必须上线\n运营: 周五前回复用户反馈",
               type="textarea", rows=5)
        ], "录入", "clipboard", "一行一条对话，自动识别发送者、截止时间与优先级"),
        _a("查看待办", "待办列表", group="查询", icon="clipboard"),
        _a("早间简报", "简报 早", group="查询", icon="sun"),
        _a("晚间简报", "简报 晚", group="查询", icon="moon"),
        _a("完成待办", "完成 {id}", [_f("id", "待办 ID", "12", type="number")], "管理", "check"),
    ],
    "wx-social-crm": [
        _a("添加好友", "好友添加 {name} [生日{birthday}] [喜好={likes}] [备注={note}]", [
            _f("name", "姓名", "张三"),
            _f("birthday", "生日", "05-20", required=False),
            _f("likes", "喜好", "咖啡,摄影", required=False),
            _f("note", "备注", "大学室友", required=False),
        ], "录入", "users"),
        _a("查看好友", "好友 {name}", [_f("name", "姓名", "张三")], "查询", "user"),
        _a("登记借出", "借出 {name} 《{item}》 期限{days}天", [
            _f("name", "借给谁", "张三"),
            _f("item", "物品", "深入理解计算机系统"),
            _f("days", "期限(天)", "30", type="number"),
        ], "记录", "package"),
        _a("登记归还", "归还 {name} {item}", [
            _f("name", "谁还的", "张三"), _f("item", "物品", "深入理解计算机系统"),
        ], "记录", "check-circle"),
        _a("约饭备忘", "备忘 {title} {friend} {when}", [
            _f("title", "事项", "约饭"),
            _f("friend", "和谁", "王五"),
            _f("when", "时间", "下周五"),
        ], "记录", "calendar"),
        _a("临期提醒", "提醒", group="查询", icon="alarm"),
    ],
    "wx-group-radar": [
        _a("粘贴群聊生成摘要", "{text}", [
            _f("text", "群聊记录", "张三: 域名续费方案定了\n李四: 收到\n王五: 哈哈哈",
               type="textarea", rows=6)
        ], "录入", "radar", "格式：发送者: 内容，一行一条"),
        _a("摘要历史", "摘要历史", group="查询", icon="scroll"),
    ],
    "wx-quick-ledger": [
        _a("记一笔支出", "记一笔 {item} {amount}元 [{note}]", [
            _f("item", "项目", "午餐"),
            _f("amount", "金额", "28", type="number"),
            _f("note", "备注", "加班餐", required=False),
        ], "记账", "wallet"),
        _a("记一笔收入", "收入 {item} {amount}", [
            _f("item", "来源", "工资"), _f("amount", "金额", "12000", type="number"),
        ], "记账", "arrow-down"),
        _a("AA 分账", "AA {item} {amount} {people}人", [
            _f("item", "项目", "聚餐"),
            _f("amount", "总额", "400", type="number"),
            _f("people", "人数", "4", type="number"),
        ], "记账", "users"),
        _a("本月账单", "账单", group="查询", icon="file-text"),
        _a("月度报表", "报表", group="查询", icon="table"),
        _a("往来账单", "往来 {name}", [_f("name", "好友", "张三")], "查询", "users"),
    ],
    "wx-file-secretary": [
        _a("归档预览", "归档 {path} [项目={project}]", [
            _f("path", "文件路径", "D:/docs/年度报告 v2 final.docx"),
            _f("project", "项目标签", "年度总结", required=False),
        ], "操作", "folder", "先预览重命名结果，确认后再执行"),
        _a("执行归档", "归档执行", group="操作", icon="check-circle"),
        _a("检索文件", "检索 {kw}", [_f("kw", "关键词", "年度报告")], "查询", "search"),
        _a("文件列表", "文件列表", group="查询", icon="layers"),
    ],
    "wx-life-cron": [
        _a("新建提醒", "提醒 {when} {title}", [
            _f("when", "周期/时间", "每天 22:00", ),
            _f("title", "提醒内容", "健身打卡"),
        ], "录入", "alarm", "支持：2026-12-01 / 每天 / 每周一 / 每月1号"),
        _a("打卡", "打卡 {title}", [_f("title", "提醒标题", "健身打卡")], "操作", "check-circle"),
        _a("顺延提醒", "顺延 {id} {days}天", [
            _f("id", "提醒 ID", "3", type="number"), _f("days", "推迟天数", "1", type="number"),
        ], "管理", "arrow-right"),
        _a("提醒清单", "清单", group="查询", icon="scroll"),
    ],
    "wx-habit-coach": [
        _a("新建习惯", "习惯 {name} 每周{target}次", [
            _f("name", "习惯名", "早起"), _f("target", "每周次数", "7", type="number"),
        ], "习惯", "activity"),
        _a("打个卡", "打卡 {name}", [_f("name", "习惯名", "早起")], "习惯", "check-circle"),
        _a("习惯列表", "习惯列表", group="查询", icon="layers"),
        _a("习惯详情", "习惯 {name}", [_f("name", "习惯名", "早起")], "查询", "activity"),
        _a("本周周报", "周报", group="查询", icon="table"),
    ],
    "wx-budget-guard": [
        _a("设置总预算", "预算 总 {amount}", [_f("amount", "月度总额", "3000", type="number")],
           "预算", "shield"),
        _a("设置分类预算", "预算 {category} {amount}", [
            _f("category", "分类", "餐饮", type="select",
               options=["餐饮", "交通", "购物", "娱乐", "居住", "医疗", "教育", "通讯", "其他"]),
            _f("amount", "额度", "800", type="number"),
        ], "预算", "tag"),
        _a("执行情况", "预算", group="查询", icon="activity"),
        _a("消费分析", "预算分析", group="查询", icon="table"),
    ],
    "wx-subscription-keeper": [
        _a("登记订阅", "订阅 {name} {price}/{cycle} 到期{due}", [
            _f("name", "名称", "Netflix"),
            _f("price", "价格", "68", type="number"),
            _f("cycle", "周期", "月", type="select", options=["月", "季", "年"]),
            _f("due", "到期日", "12-05"),
        ], "订阅", "repeat"),
        _a("订阅列表", "订阅列表", group="查询", icon="layers"),
        _a("年化支出", "订阅支出", group="查询", icon="wallet"),
        _a("临期检查", "即将到期 {days}", [_f("days", "天数", "14", type="number")], "查询", "alarm"),
        _a("退订", "退订 {name}", [_f("name", "名称", "Netflix")], "管理", "x"),
    ],
    "wx-vehicle-keeper": [
        _a("登记车辆事项", "车辆 {name} 到期 {due} [周期{cycle}月]", [
            _f("name", "事项", "保养"),
            _f("due", "到期日", "2027-03-01"),
            _f("cycle", "周期(月)", "12", type="number", required=False),
        ], "录入", "activity"),
        _a("登记证件事项", "证件 {name} 到期 {due} [周期{cycle}月]", [
            _f("name", "证件", "驾照"),
            _f("due", "到期日", "2028-06-15"),
            _f("cycle", "周期(月)", "120", type="number", required=False),
        ], "录入", "file-text"),
        _a("到期清单", "到期", group="查询", icon="alarm"),
        _a("标记完成", "完成 {name}", [_f("name", "事项", "保养")], "管理", "check-circle",
           "按登记周期自动顺延下次到期日"),
        _a("车辆列表", "车辆列表", group="查询", icon="layers"),
        _a("证件列表", "证件列表", group="查询", icon="file-text"),
    ],
    "wx-shopping-list": [
        _a("新建清单", "清单 {name}", [_f("name", "清单名", "买菜")], "清单", "package"),
        _a("加物品", "加 {list} {item} [{qty}]", [
            _f("list", "清单", "买菜"),
            _f("item", "物品", "西红柿"),
            _f("qty", "数量", "2斤", required=False),
        ], "清单", "plus"),
        _a("勾选已买", "买 {item}", [_f("item", "物品", "西红柿")], "清单", "check"),
        _a("查看清单", "清单 {name}", [_f("name", "清单名", "买菜")], "查询", "layers"),
        _a("全部清单", "清单列表", group="查询", icon="layers"),
        _a("清理已买", "清空 {name}", [_f("name", "清单名", "买菜")], "管理", "eraser"),
    ],
    "wx-recipe-book": [
        _a("收录菜谱", "菜谱 {name} 食材={ingredients} 步骤={steps}", [
            _f("name", "菜名", "番茄炒蛋"),
            _f("ingredients", "食材", "番茄,鸡蛋"),
            _f("steps", "步骤", "打蛋;炒蛋;下番茄;调味", rows=3),
        ], "录入", "file-text"),
        _a("搜索菜谱", "菜谱 {kw}", [_f("kw", "菜名或食材", "番茄")], "查询", "search"),
        _a("今天吃什么", "今天吃什么", group="查询", icon="sparkles"),
        _a("菜谱列表", "菜谱列表", group="查询", icon="layers"),
        _a("记录做了一次", "做了 {name}", [_f("name", "菜名", "番茄炒蛋")], "管理", "check-circle"),
    ],

    # ---------------------------------------------------------------- Telegram
    "tg-restricted-relay": [
        _a("预览导出包", "预览 [{expr}]", [_f("expr", "筛选（可留空）", "type=photo,video", required=False)],
           "转发", "filter"),
        _a("加入队列", "入队 [{expr}]", [_f("expr", "筛选（可留空）", "type=photo", required=False)],
           "转发", "inbox"),
        _a("处理一批", "处理 {n}", [_f("n", "条数", "10", type="number")], "转发", "play"),
        _a("队列状态", "/status", group="查询", icon="activity"),
        _a("暂停", "/pause", group="管理", icon="pause"),
        _a("恢复", "/resume", group="管理", icon="play"),
        _a("断点恢复", "断点恢复", group="管理", icon="rotate"),
        _a("重试失败", "/retry_failed", group="管理", icon="refresh"),
    ],
    "tg-omni-collector": [
        _a("收藏链接", "收藏 {url} [{note}]", [
            _f("url", "链接", "https://github.com/example/domain-monitor"),
            _f("note", "备注", "域名监控脚本", required=False),
        ], "收集", "inbox"),
        _a("收藏笔记", "{text}", [_f("text", "内容", "FTS5 中文检索实践\n采用双字切分 + 短语匹配", type="textarea", rows=4)],
           "收集", "file-text"),
        _a("最近收藏", "/list", group="查询", icon="layers"),
        _a("收集统计", "/stats", group="查询", icon="table"),
    ],
    "tg-deep-search": [
        _a("全文检索", "/s {kw}", [_f("kw", "关键词", "域名")], "查询", "search"),
        _a("按标签检索", "/s {kw} tag:{tag}", [
            _f("kw", "关键词", "监控"), _f("tag", "标签", "代码"),
        ], "查询", "tag"),
        _a("标签列表", "/tags", group="查询", icon="tag"),
    ],
    "tg-rss-monitor": [
        _a("订阅源", "订阅 {url} [{keywords}]", [
            _f("url", "RSS 地址", "https://example.com/ops-feed.xml"),
            _f("keywords", "过滤关键词", "发布,告警", required=False),
        ], "订阅", "rss"),
        _a("立即抓取", "抓取", group="操作", icon="refresh"),
        _a("订阅列表", "订阅列表", group="查询", icon="layers"),
        _a("退订", "退订 {url}", [_f("url", "RSS 地址", "https://example.com/ops-feed.xml")], "管理", "x"),
    ],
    "tg-infra-watch": [
        _a("上报心跳", "心跳 {host}", [_f("host", "主机名", "web-prod-01")], "巡检", "activity"),
        _a("上报告警", "告警 {host} {content} {level}", [
            _f("host", "主机名", "db-master"),
            _f("content", "告警内容", "CPU 使用率 92%"),
            _f("level", "级别", "critical", type="select", options=["info", "warn", "critical"]),
        ], "巡检", "alert"),
        _a("静默主机", "静默 {host} {minutes}", [
            _f("host", "主机名", "db-master"), _f("minutes", "分钟", "60", type="number", default="60"),
        ], "管理", "moon"),
        _a("主机状态", "/status", group="查询", icon="activity"),
    ],
    "tg-link-toolbox": [
        _a("清洗链接", "清洗 {url}", [_f("url", "链接", "https://example.com/a?utm_source=x&fbclid=y")],
           "链接", "filter", "去掉 utm/fbclid 等跟踪参数"),
        _a("提取链接", "提取 {text}", [_f("text", "包含链接的文本", "看这个 https://a.com/x 和 https://b.com/y", type="textarea", rows=3)],
           "链接", "search"),
        _a("生成短码", "短链 {url}", [_f("url", "链接", "https://example.com/very/long/path")], "链接", "corner-down-left"),
        _a("还原短码", "展开 {code}", [_f("code", "短码", "db12e9")], "查询", "arrow-right"),
        _a("链接统计", "链接统计", group="查询", icon="table"),
    ],
    "tg-keyword-radar": [
        _a("订阅关键词", "关键词 加 {word}", [_f("word", "关键词", "漏洞")], "关键词", "plus"),
        _a("取消关键词", "关键词 删 {word}", [_f("word", "关键词", "漏洞")], "关键词", "x"),
        _a("关键词列表", "关键词 列表", group="查询", icon="tag"),
        _a("扫描全库", "雷达 [{n}]", [_f("n", "扫描条数", "300", type="number", required=False)], "查询", "radar"),
    ],
    "tg-release-watch": [
        _a("订阅仓库", "监控 add {repo}", [_f("repo", "仓库", "owner/repo 例如 sqlite/sqlite")],
           "监控", "tag"),
        _a("取消监控", "监控 rm {repo}", [_f("repo", "仓库", "sqlite/sqlite")], "监控", "x"),
        _a("检查更新", "检查更新", group="查询", icon="refresh"),
        _a("监控列表", "监控列表", group="查询", icon="layers"),
    ],
    "tg-media-indexer": [
        _a("扫描目录", "索引 {dir}", [_f("dir", "目录路径", "./downloads")], "索引", "folder"),
        _a("类型统计", "索引统计", group="查询", icon="table"),
        _a("重复文件", "重复文件", group="查询", icon="layers"),
        _a("大文件排行", "大文件 {n}", [_f("n", "数量", "10", type="number")], "查询", "arrow-up"),
    ],
    "tg-form-collector": [
        _a("发起活动", "发起 {name} [限{limit}人] [截止{deadline}]", [
            _f("name", "活动名", "周五聚餐"),
            _f("limit", "人数上限", "10", type="number", required=False),
            _f("deadline", "截止日期", "12-31", required=False),
        ], "活动", "calendar"),
        _a("报名", "报名 {name}", [_f("name", "活动名", "周五聚餐")], "活动", "plus"),
        _a("取消报名", "取消报名 {name}", [_f("name", "活动名", "周五聚餐")], "活动", "x"),
        _a("查看名单", "名单 {name}", [_f("name", "活动名", "周五聚餐")], "查询", "users"),
        _a("活动列表", "活动列表", group="查询", icon="layers"),
        _a("结束活动", "结束 {name}", [_f("name", "活动名", "周五聚餐")], "管理", "check-circle"),
    ],

    # ---------------------------------------------------------------- 飞书
    "feishu-domain-guard": [
        _a("录入域名", "录入域名 域名={domain} 注册商={registrar} 到期日期={due} [续费价格={price}] 自动续费={auto}", [
            _f("domain", "域名", "demo-site.com"),
            _f("registrar", "注册商", "阿里云", type="select",
               options=["阿里云", "腾讯云", "Cloudflare", "Namecheap", "GoDaddy", "其他"]),
            _f("due", "到期日期", "2027-06-01"),
            _f("price", "续费价格", "72", type="number", required=False),
            _f("auto", "自动续费", "开启", type="select", options=["开启", "关闭"]),
        ], "域名", "globe"),
        _a("立即巡检", "巡检", group="操作", icon="radar"),
        _a("域名列表", "域名列表", group="查询", icon="layers"),
        _a("标记已续费", "标记续费 {id}", [_f("id", "记录 ID", "1", type="number")], "管理", "refresh"),
    ],
    "feishu-vault-sync": [
        _a("录入账号", "录入账号 平台={platform} 账号={account} [邮箱={email}] 分类={category} 2FA={twofa} [密码={password}]", [
            _f("platform", "平台", "GitHub"),
            _f("account", "账号", "octocat_dev"),
            _f("email", "邮箱", "dev@example.com", required=False),
            _f("category", "分类", "开发运维", type="select",
               options=["开发运维", "云服务", "社交邮箱", "购物/生活", "媒体/订阅", "其他"]),
            _f("twofa", "2FA 方式", "验证器App(TOTP)", type="select",
               options=["验证器App(TOTP)", "邮箱验证码", "短信验证", "硬件密钥", "未开启"]),
            _f("password", "密码/凭证", "自动加密存储，不会回显", type="password", required=False),
        ], "账号", "key", "密码会以 ENC:v1 加密落库，任何地方都不回显明文"),
        _a("查账号", "查账号 {kw}", [_f("kw", "关键词", "GitHub")], "查询", "search"),
        _a("账号列表", "账号列表", group="查询", icon="lock"),
        _a("标记改密", "标记改密 {id}", [_f("id", "记录 ID", "2", type="number")], "管理", "alert"),
    ],
    "feishu-bitable-reporter": [
        _a("巡检周报", "巡检周报", group="查询", icon="table"),
        _a("表格统计", "表格统计", group="查询", icon="activity"),
    ],
    "feishu-contract-guard": [
        _a("录入合同", "录入合同 名称={name} [对方={party}] 类型={type} [金额={amount}] 到期={due} [负责人={owner}]", [
            _f("name", "合同名称", "年度运维服务"),
            _f("party", "对方单位", "云端科技", required=False),
            _f("type", "类型", "服务", type="select", options=["服务", "采购", "租赁", "劳务", "框架", "其他"]),
            _f("amount", "金额", "60000", type="number", required=False),
            _f("due", "到期日期", "2027-03-31"),
            _f("owner", "负责人", "张三", required=False),
        ], "合同", "file-text"),
        _a("合同列表", "合同列表", group="查询", icon="layers"),
        _a("合同巡检", "合同巡检", group="操作", icon="radar"),
        _a("续签", "续签 {id} {months}", [
            _f("id", "合同 ID", "1", type="number"),
            _f("months", "顺延月数", "12", type="number", required=False),
        ], "管理", "refresh"),
    ],
    "feishu-asset-ledger": [
        _a("录入设备", "录入设备 编号={code} 名称={name} 类型={type} [保修={warranty}]", [
            _f("code", "设备编号", "NB-001"),
            _f("name", "设备名称", "MacBook Pro"),
            _f("type", "类型", "笔记本", type="select",
               options=["笔记本", "台式机", "显示器", "手机", "平板", "外设", "网络设备", "其他"]),
            _f("warranty", "保修到期", "2027-06-01", required=False),
        ], "设备", "cpu"),
        _a("领用设备", "领用 {code} {user}", [
            _f("code", "设备编号", "NB-001"), _f("user", "领用人", "张三"),
        ], "设备", "user"),
        _a("归还设备", "归还 {code}", [_f("code", "设备编号", "NB-001")], "设备", "package"),
        _a("报修", "报修 {code}", [_f("code", "设备编号", "NB-001")], "设备", "alert"),
        _a("设备列表", "设备列表 {status}", [
            _f("status", "状态筛选", "", type="select", required=False,
               options=["", "在库", "使用中", "维修中", "已报废"])
        ], "查询", "layers"),
        _a("保修预警", "保修预警", group="查询", icon="shield"),
    ],
    "feishu-oncall-roster": [
        _a("设置轮值", "排班 {members}", [_f("members", "成员（逗号分隔）", "张三,李四,王五")], "排班", "users"),
        _a("今日值班", "今日值班", group="查询", icon="calendar"),
        _a("下周值班", "下周值班", group="查询", icon="calendar"),
        _a("排班表", "排班表", group="查询", icon="table"),
        _a("换班", "换班 {a} {b}", [_f("a", "成员 A", "张三"), _f("b", "成员 B", "李四")], "管理", "rotate"),
    ],

    # ---------------------------------------------------------------- 通用
    "core-help-center": [
        _a("全部能力", "帮助", group="帮助", icon="info"),
        _a("搜索功能", "帮助 {kw}", [_f("kw", "关键词", "记账")], "帮助", "search"),
        _a("查看某个机器人", "帮助 {bot_id}", [_f("bot_id", "机器人 ID", "wx-quick-ledger")], "帮助", "bot"),
        _a("精简清单", "功能清单", group="帮助", icon="layers"),
    ],
    "core-omni-search": [
        _a("全库搜索", "搜 {kw}", [_f("kw", "关键词", "域名")], "搜索", "search"),
        _a("限定模块搜索", "搜 {kw} bot={bot}", [
            _f("kw", "关键词", "张三"),
            _f("bot", "机器人 ID", "wx-social-crm", type="select",
               options=["", "wx-social-crm", "wx-quick-ledger", "tg-omni-collector", "feishu-domain-guard"]),
        ], "搜索", "filter"),
        _a("收录量排行", "搜索统计", group="查询", icon="table"),
    ],
}


def actions_for(bot_id: str) -> list[dict]:
    return ACTIONS.get(bot_id, [])
