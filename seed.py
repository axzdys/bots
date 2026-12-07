"""演示数据灌入（幂等）：仅在库为空时写入，覆盖任务书验收要求的四态域名、
敏感凭证/未开启 2FA 账号、导出包队列等场景。"""
from datetime import date, timedelta

from samples.make_sample_export import ensure_sample_package


def seed_demo(rt) -> dict:
    """向运行时灌入演示数据。返回各部分写入数量。"""
    db = rt.db
    seeded = {}

    # ---------- 飞书《域名资产表》：正常 / 30天内临期 / 7天内紧急 / 已过期 ----------
    domain_count = rt.bitable.count("域名资产表")
    if domain_count == 0:
        today = date.today()
        g = rt.bots["feishu-domain-guard"].bitable
        rows = [
            {"域名": "example.com", "注册商": "阿里云", "DNS托管": "阿里云DNS", "到期日期": (today + timedelta(days=180)).isoformat(),
             "自动续费": "开启", "续费价格": 72, "用途与备注": "主站与官网", "预警状态": "正常"},
            {"域名": "myblog.cn", "注册商": "腾讯云", "DNS托管": "腾讯云DNSPod", "到期日期": (today + timedelta(days=22)).isoformat(),
             "自动续费": "关闭", "续费价格": 45, "用途与备注": "个人博客", "预警状态": "30天内临期"},
            {"域名": "api-lab.dev", "注册商": "Cloudflare", "DNS托管": "Cloudflare DNS", "到期日期": (today + timedelta(days=5)).isoformat(),
             "自动续费": "关闭", "续费价格": 12, "用途与备注": "接口实验环境", "预警状态": "7天内紧急"},
            {"域名": "old-forum.net", "注册商": "Namecheap", "DNS托管": "Cloudflare DNS", "到期日期": (today - timedelta(days=9)).isoformat(),
             "自动续费": "关闭", "续费价格": 98, "用途与备注": "老论坛归档站，待决定是否续费", "预警状态": "已过期"},
        ]
        for r in rows:
            rid = g.add_record("域名资产表", r)
            rt.bots["feishu-domain-guard"]._inspect_record(rid)
        seeded["domains"] = len(rows)

    # ---------- 飞书《账号资产表》：加密凭证 + 未开启 2FA ----------
    if rt.bitable.count("账号资产表") == 0:
        vault = rt.bots["feishu-vault-sync"]
        from datetime import date as _d

        v = vault.bitable
        accounts = [
            {"平台/服务名称": "GitHub", "账号/用户名": "octocat_dev", "绑定邮箱": "dev@example.com",
             "分类标签": "开发运维", "登录地址": "https://github.com/login",
             "2FA/验证方式": "验证器App(TOTP)", "加密凭证/密码提示": vault.crypto.encrypt("Gh#2026!secure"),
             "安全状态": "正常", "最近修改时间": _d.today().isoformat(), "备注": "主开发账号"},
            {"平台/服务名称": "老论坛账号", "账号/用户名": "legacy_user", "绑定邮箱": "legacy@mail.com",
             "分类标签": "社交邮箱", "登录地址": "https://bbs.example.net/signin",
             "2FA/验证方式": "未开启", "加密凭证/密码提示": vault.crypto.encrypt("legacy-pass-001"),
             "安全状态": "待补全2FA", "最近修改时间": _d.today().isoformat(), "备注": "2018 年注册，未开启两步验证"},
            {"平台/服务名称": "云服务器控制台", "账号/用户名": "ops_admin", "绑定邮箱": "ops@example.com",
             "分类标签": "云服务", "登录地址": "https://console.cloud.example.com",
             "2FA/验证方式": "短信验证", "加密凭证/密码提示": vault.crypto.encrypt("Ops!2024old"),
             "安全状态": "建议改密", "最近修改时间": (date.today() - timedelta(days=200)).isoformat(), "备注": "密码超 200 天未更换"},
            {"平台/服务名称": "流媒体订阅", "账号/用户名": "movie_fan", "绑定邮箱": "fan@example.com",
             "分类标签": "媒体/订阅", "登录地址": "https://media.example.com",
             "2FA/验证方式": "邮箱验证码", "加密凭证/密码提示": vault.crypto.encrypt("movie2026"),
             "安全状态": "已停用", "最近修改时间": (date.today() - timedelta(days=90)).isoformat(), "备注": "已退订停用"},
        ]
        for a in accounts:
            v.add_record("账号资产表", a)
        seeded["accounts"] = len(accounts)

    # ---------- Telegram 收集器资源 + 队列演示 ----------
    if not db.find_records("tg-omni-collector", "resource", limit=1):
        for text in [
            "收藏 https://github.com/example/domain-monitor 域名到期监控脚本",
            "FTS5 中文检索实践笔记\n采用双字切分 + 短语匹配，LIKE 兜底单字查询",
            "收藏 https://developer.mozilla.org/zh-CN/docs/Web/API MDN Web API 文档",
        ]:
            rt.bus.send_simulated("tg-omni-collector", text)
        seeded["resources"] = 3

    if rt.relay_queue.stats()["total"] == 0:
        try:
            from bots.telegram.export_parser import ExportPackage, apply_filter, filter_from_expr, to_queue_items

            pkg = ExportPackage(ensure_sample_package())
            selected, stats = apply_filter(pkg.parse(), filter_from_expr(""))
            rt.relay_queue.enqueue(to_queue_items(selected, source=str(pkg.root)))
            seeded["relay_jobs"] = len(selected)
        except FileNotFoundError:
            seeded["relay_jobs"] = 0

    # RSS 订阅（演示源已在运行时注册 mock 抓取）
    if not db.find_records("tg-rss-monitor", "feed", limit=1):
        rt.bus.send_simulated("tg-rss-monitor", "订阅 https://example.com/ops-feed.xml 发布,告警")
        seeded["rss_feeds"] = 1

    # ---------- 微信演示数据 ----------
    if not db.find_records("wx-work-copilot", "todo", limit=1):
        rt.bus.send_simulated("wx-work-copilot",
                              "老板: P0 紧急：今天下班前提交 Q4 预算表\n"
                              "同事: 记得 12月5日 前完成安全培训报名\n"
                              "同事: 有空时整理一下服务器账号清单")
        seeded["todos"] = 3

    if not db.find_records("wx-quick-ledger", "expense", limit=1):
        for t in ["记一笔 午餐 28元 工作餐", "记一笔 地铁 4元", "记一笔 咖啡 18元", "收入 工资 12000", "AA 团建聚餐 400 4人"]:
            rt.bus.send_simulated("wx-quick-ledger", t)
        seeded["ledger"] = 5

    if not db.find_records("wx-social-crm", "friend", limit=1):
        soon = (date.today() + timedelta(days=9)).strftime("%m-%d")
        rt.bus.send_simulated("wx-social-crm", f"好友添加 陈晨 生日{soon} 喜好=咖啡,摄影 备注=产品同学")
        rt.bus.send_simulated("wx-social-crm", "好友添加 老周 生日03-15 喜好=爬山 备注=老同学")
        rt.bus.send_simulated("wx-social-crm", "借出 老周 《深入理解计算机系统》 期限30天")
        seeded["friends"] = 2

    if not db.find_records("wx-life-cron", "reminder", limit=1):
        rt.bus.send_simulated("wx-life-cron", "提醒 每天 22:00 健身打卡")
        rt.bus.send_simulated("wx-life-cron", "提醒 每月10号 缴物业费")
        rt.bus.send_simulated("wx-life-cron", f"提醒 {(date.today() + timedelta(days=20)).isoformat()} 汽车保养")
        seeded["reminders"] = 3

    if not db.find_records("wx-group-radar", "digest", limit=1):
        rt.bus.send_simulated("wx-group-radar",
                              "张三: 域名续费方案定了，统一走阿里云，明天提交工单\n"
                              "李四: 收到\n"
                              "张三: 监控面板已更新 https://grafana.example.com/d/abc\n"
                              "王五: 哈哈哈\n"
                              "李四: 服务器磁盘快满了，本周五前清理日志\n"
                              "赵六: SSL证书什么时候更新？谁负责？")
        seeded["digest"] = 1

    if not db.find_records("tg-infra-watch", "heartbeat", limit=1):
        rt.bus.send_simulated("tg-infra-watch", "心跳 web-prod-01")
        rt.bus.send_simulated("tg-infra-watch", "心跳 db-master")
        rt.bus.send_simulated("tg-infra-watch", "告警 db-master CPU 使用率 92% critical")
        seeded["infra"] = 3

    # ---------- 第五批：新增机器人的演示数据 ----------
    if not db.find_records("wx-habit-coach", "habit", limit=1):
        rt.bus.send_simulated("wx-habit-coach", "习惯 早起")
        rt.bus.send_simulated("wx-habit-coach", "习惯 跑步 每周3次")
        rt.bus.send_simulated("wx-habit-coach", "打卡 早起")
        seeded["habits"] = 2

    if not db.find_records("wx-budget-guard", "budget", limit=1):
        rt.bus.send_simulated("wx-budget-guard", "预算 总 3000")
        rt.bus.send_simulated("wx-budget-guard", "预算 餐饮 800")
        seeded["budgets"] = 2

    if not db.find_records("wx-subscription-keeper", "subscription", limit=1):
        soon = (date.today() + timedelta(days=9)).strftime("%m-%d")
        rt.bus.send_simulated("wx-subscription-keeper", f"订阅 音乐会员 25/月 到期{soon}")
        rt.bus.send_simulated("wx-subscription-keeper", f"订阅 云盘 199/年 到期{(date.today() + timedelta(days=120)).isoformat()}")
        seeded["subscriptions"] = 2

    if not db.find_records("wx-vehicle-keeper", "expiry", limit=1):
        rt.bus.send_simulated("wx-vehicle-keeper", f"车辆 保养 到期 {(date.today() + timedelta(days=25)).isoformat()} 周期12月")
        rt.bus.send_simulated("wx-vehicle-keeper", f"证件 驾照 到期 {(date.today() + timedelta(days=600)).isoformat()}")
        seeded["expiry"] = 2

    if not db.find_records("wx-shopping-list", "list", limit=1):
        rt.bus.send_simulated("wx-shopping-list", "清单 买菜")
        rt.bus.send_simulated("wx-shopping-list", "加 买菜 西红柿 2斤")
        rt.bus.send_simulated("wx-shopping-list", "加 买菜 鸡蛋 1盒")
        rt.bus.send_simulated("wx-shopping-list", "加 买菜 牛奶")
        seeded["shopping"] = 1

    if not db.find_records("wx-recipe-book", "recipe", limit=1):
        rt.bus.send_simulated("wx-recipe-book", "菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋;下番茄;调味")
        rt.bus.send_simulated("wx-recipe-book", "菜谱 青椒肉丝 食材=青椒,肉丝 步骤=腌肉;炒肉;下青椒")
        seeded["recipes"] = 2

    if not db.find_records("tg-link-toolbox", "link", limit=1):
        rt.bus.send_simulated("tg-link-toolbox", "清洗 https://example.com/guide?id=7&utm_source=tg&utm_medium=share")
        rt.bus.send_simulated("tg-link-toolbox", "清洗 https://docs.example.com/api?spm=a1z.123&ref=home")
        seeded["links"] = 2

    if not db.find_records("tg-keyword-radar", "keyword", limit=1):
        rt.bus.send_simulated("tg-keyword-radar", "关键词 加 域名")
        rt.bus.send_simulated("tg-keyword-radar", "关键词 加 监控")
        seeded["keywords"] = 2

    if not db.find_records("tg-release-watch", "repo", limit=1):
        rt.bus.send_simulated("tg-release-watch", "监控 add sqlite/sqlite")
        rt.bus.send_simulated("tg-release-watch", "监控 add curl/curl")
        seeded["repos"] = 2

    if not rt.bitable.count("合同台账"):
        soon = (date.today() + timedelta(days=18)).isoformat()
        far = (date.today() + timedelta(days=240)).isoformat()
        rt.bus.send_simulated("feishu-contract-guard",
                              f"录入合同 名称=年度运维服务 对方=云端科技 类型=服务 金额=60000 到期={soon} 负责人=张三")
        rt.bus.send_simulated("feishu-contract-guard",
                              f"录入合同 名称=办公室租赁 对方=创业园区 类型=租赁 金额=120000 到期={far} 负责人=李四")
        seeded["contracts"] = 2

    if not rt.bitable.count("设备台账"):
        rt.bus.send_simulated("feishu-asset-ledger", "录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本 保修=2026-12-10")
        rt.bus.send_simulated("feishu-asset-ledger", "录入设备 编号=MN-002 名称=Dell 27寸 类型=显示器 保修=2029-01-01")
        rt.bus.send_simulated("feishu-asset-ledger", "领用 NB-001 张三")
        seeded["assets"] = 2

    if not db.find_records("feishu-oncall-roster", "roster", limit=1):
        rt.bus.send_simulated("feishu-oncall-roster", "排班 张三,李四,王五")
        seeded["roster"] = 1

    db.audit("system", "runtime", "seed_demo", f"演示数据灌入完成：{seeded}")
    return seeded
