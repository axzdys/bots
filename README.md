# 统一底座微信 / Telegram / 飞书三平台全能机器人套件

一套覆盖 **微信、Telegram、飞书** 三大平台的 **30 个机器人**，共享统一底座
（SQLite + FTS5 全文检索、加密/脱敏模块、本地仿真通道）。**无需任何真实
平台 Token 或外网环境**即可全量跑通、测试与验收；需要时按本文档步骤切换到
真实通道。

每个平台对外只有**一个机器人身份**，内部按指令自动分派到对应功能模块
（详见第 3 节与「帮助中心」）。

> **开箱即用**：仓库自带便携版 Python 3.12，核心功能（本地仿真模式）纯标准库、
> 零第三方依赖，不需要任何真实平台 Token 或外网。只有接真实飞书通道时需额外
> `pip install lark-oapi`，不装会自动降级并在设置页明确提示。详见下一节。

---

## 0. 快速开始（本地运行，无需服务器）

**这是一个跑在你自己电脑上的本地控制台**：只监听 `127.0.0.1`，不对外开放，
不需要云服务器、不需要域名、不需要备案、也不需要外网。装好即用。

### 0.1 前置条件

| 项 | 要求 |
|---|---|
| 操作系统 | Windows 10 / 11 |
| Python | **不需要自己装**，仓库自带便携版 3.12（`.runtime/python-embed/`） |
| Node / 数据库 | 不需要，前端零依赖、数据用 SQLite |
| 磁盘 | 约 60 MB（运行时 + 演示数据） |
| 网络 | 本地仿真模式完全离线可用 |

### 0.2 启动（三种方式任选）

**方式 A：双击 `start.bat`（最简单）**

仓库根目录的 `start.bat` 会自动挑选解释器（优先内置便携版）并带好 UTF-8 环境变量，
双击即可，窗口保持打开就是服务在跑。

**方式 B：命令行（推荐，方便看日志）**

```bat
cd D:\document\00_ai_workspace\bot
set PYTHONUTF8=1
.runtime\python-embed\python.exe start.py --fresh
```

**方式 C：本机已装 Python 3.10+**

```bat
cd D:\document\00_ai_workspace\bot
python start.py --fresh
```

`--fresh` 只在**首次运行**时加，用来重建演示数据；之后正常启动去掉它，已有数据会保留。

### 0.3 打开与停止

- 浏览器访问 **<http://127.0.0.1:8765>**
- 停止服务：在运行窗口按 `Ctrl + C`，或直接关闭该命令行窗口
- 端口被占用时：`set WEB_CONSOLE_PORT=8800` 再启动（或改 `.env`），然后访问新端口

### 0.4 文件都放在哪

| 路径 | 内容 | 能否删除 |
|---|---|---|
| `data/botsuite.db` | 全部业务数据：机器人记录、转发队列、两张多维表格、审计日志 | 删了就回到初始状态 |
| `.env` | 配置项（在设置页点保存时自动写入）；首次可不存在 | 可删，删了用默认/仿真配置 |
| `.runtime/` | 便携版 Python | 删了需重新下载运行时 |
| `apps/web-console/static/` | 前端页面，改完刷新浏览器即生效，无需构建 | — |

### 0.5 什么时候才需要部署到服务器

**默认不需要。** 本地跑就够用，以下两种情况才考虑换地方：

- **想让同事或手机访问**：控制台默认只听 `127.0.0.1`，要对外需改 `WEB_CONSOLE_HOST=0.0.0.0`
  并用反向代理加认证（详见第 4 节与第 7 节）。注意这是无登录态的本地工具，**不要直接暴露到公网**。
- **想 7×24 挂机跑定时任务**：放到一台常开的机器或服务器上，按第 7 节配真实通道即可。

除此之外（本机体验、开发调试、验收演示），本地运行完全够。

真要部署时怎么做，见 **[第 10 节 · 部署到服务器](#10-部署到服务器可选)**（含 SSH 隧道、组网、反向代理三种方案与安全清单）。

---

## 1. 目录结构

```
bot/
├── start.py                    # 一键启动：灌演示数据 + Web 控制台
├── start.bat                   # 双击启动（自动选解释器，无需命令行）
├── run_all_tests.py            # 全量测试运行器（330 用例）
├── bootstrap.py                # sys.path 引导 + .env 加载
├── runtime_context.py          # 统一运行时上下文（DB/总线/30 机器人/调度器）
├── seed.py                     # 演示数据灌入（幂等）
├── console_loader.py           # 加载 web-console（目录名含连字符）
├── .env.example                # 环境变量模板（复制为 .env）
├── requirements.txt            # 唯一外部依赖（飞书官方 SDK，可选）
├── PROGRESS.md                 # 构建进度与验收记录
│
├── scripts/                    # ★ 工程工具
│   ├── secret_guard.py         # 提交前密钥/敏感文件扫描
│   └── install_git_hooks.py    # 安装 pre-commit 钩子（每台机器一次）
│
├── packages/core/              # ★ 共享底座
│   └── core/
│       ├── db.py               # SQLite(WAL) + FTS5 + KV + 审计（中文双字切分检索）
│       ├── crypto.py           # ENC:v1 加密（PBKDF2 + HMAC-CTR + MAC）与脱敏
│       ├── bus.py              # 统一消息总线 + 本地仿真通道 + 卡片回调 + 审计脱敏
│       ├── dispatcher.py       # ★ 路由层（消息 → 功能模块；single/merge 分发）
│       ├── identity.py         # ★ allbot 身份与模块归属（开关/独立 token）
│       ├── queue.py            # 断点续传转发队列状态机（限流/FLOOD_WAIT 退避）
│       ├── scheduler.py        # 定时任务注册表
│       ├── config.py           # 环境配置读取
│       └── utils.py            # 中文日期/金额/优先级/关键词/水贴识别
│
├── bots/
│   ├── wechat/                 # ★ 微信 12 机器人（日常/朋友/生活琐事）
│   │   ├── wx_work_copilot.py      # 工作待办提取 + 早晚简报
│   │   ├── wx_social_crm.py        # 好友档案/生日/借还/约饭备忘
│   │   ├── wx_group_radar.py       # 群聊摘要雷达（水贴过滤/话题聚类）
│   │   ├── wx_quick_ledger.py      # 自然语言记账/AA 分账/月度报表
│   │   ├── wx_file_secretary.py    # 文件重命名归档/分类索引/检索
│   │   ├── wx_life_cron.py         # 周期/一次性提醒 + 打卡 + 顺延
│   │   ├── wx_habit_coach.py       # 习惯打卡/连续天数/周完成率
│   │   ├── wx_budget_guard.py      # 月度与分类预算/超支预警/月底预测
│   │   ├── wx_subscription_keeper.py  # 会员订阅到期/年化支出
│   │   ├── wx_vehicle_keeper.py    # 保养/保险/证件到期，完成后自动顺延
│   │   ├── wx_shopping_list.py     # 多份购物清单/勾选/清理
│   │   ├── wx_recipe_book.py       # 菜谱收录/食材搜索/随机推荐
│   │   ├── wx_base.py              # ★ 微信机器人基类（口语归一化/列表折叠）
│   │   └── wx_ui.py                # ★ 微信口语化解析（金额/时间/礼貌壳）
│   ├── telegram/               # ★ Telegram 10 机器人
│   │   ├── tg_channel.py          # ★ 真实通道（长轮询，纯 urllib 零依赖）
│   │   ├── tg_restricted_relay.py  # 受限频道与导出包批量转发器
│   │   ├── tg_omni_collector.py    # 链接/文章/文件收集入库
│   │   ├── tg_deep_search.py       # /s FTS5 全文检索 + 标签过滤
│   │   ├── tg_rss_monitor.py       # RSS 订阅 + 关键词过滤 + 高优推送
│   │   ├── tg_infra_watch.py       # 心跳接收/告警/静默/巡检
│   │   ├── tg_link_toolbox.py      # 链接清洗/批量提取/本地短链
│   │   ├── tg_keyword_radar.py     # 关键词订阅 + 全库扫描
│   │   ├── tg_release_watch.py     # 仓库版本监控（离线 mock）
│   │   ├── tg_media_indexer.py     # 目录索引/类型统计/重复文件/大文件
│   │   ├── tg_form_collector.py    # 活动报名接龙/名额/名单
│   │   ├── tg_base.py              # ★ TG 机器人基类（命令解析/命令菜单/键盘）
│   │   ├── tg_ui.py                # ★ 内联键盘/callback 编解码/Markdown 转义
│   │   ├── export_parser.py        # Telegram 导出包 result.json 解析器
│   │   └── download_bridge.py      # 外部下载器命令模板桥接
│   ├── feishu/                 # ★ 飞书 6 机器人（多维表格强规范联动）
│   │   ├── feishu_channel.py      # ★ 真实通道（官方 SDK lark-oapi，WS 长连接）
│   │   ├── openapi_bitable.py     # ★ 真实多维表格引擎（bitable.v1 读写）
│   │   ├── bitable.py              # 本地 Bitable 仿真引擎（字段校验/CRUD）
│   │   ├── cards.py                # 交互卡片构造器（schema 2.0 仿真）
│   │   ├── feishu_domain_guard.py  # 《域名资产表》管家（临期预警/续费回调）
│   │   ├── feishu_vault_sync.py    # 《账号资产表》安全记录员（加密/脱敏）
│   │   ├── feishu_bitable_reporter.py  # 台账巡检周报统计官
│   │   ├── feishu_contract_guard.py    # 《合同台账》到期/续签
│   │   ├── feishu_asset_ledger.py      # 《设备台账》领用归还/保修预警
│   │   └── feishu_oncall_roster.py     # 周轮值排班/换班
│   ├── actions.py              # ★ 操作面板定义（按钮的单一事实来源）
│   ├── routes.py               # ★ 路由表（一条消息该交给哪个模块）
│   └── core/                   # ★ 通用能力（跨平台）
│       ├── help_center.py          # 能力总览与按关键词检索
│       └── omni_search.py          # 跨模块全局搜索
│
├── apps/web-console/           # ★ 本地可视化联调控制台
│   ├── server.py               # stdlib HTTP 服务（REST API + 静态托管）
│   └── static/                 # 前端（深色侧栏 + 浅色工作区，零依赖 vanilla JS）
│
├── samples/
│   ├── make_sample_export.py   # 生成测试导出包（含缺失文件样本）
│   └── export_package/         # result.json + files/（3 个故意缺失）
│
├── tests/                      # 330 个自动化用例（unittest）
│   ├── test_core_db.py / test_core_crypto.py / test_core_queue.py
│   ├── test_export_parser.py / test_telegram_bots.py
│   ├── test_feishu_bots.py / test_wechat_bots.py / test_web_api.py
│   └── test_extra_bots.py      # 第五批 16 个机器人的核心指令
│
└── data/                       # 运行时生成：botsuite.db / archive/ / downloads/
```

---

## 2. 环境变量配置

复制 `.env.example` 为 `.env` 后按需修改。**全部真实凭证留空时即为本地仿真
模式**，所有机器人功能可离线跑通。

| 变量 | 说明 | 默认 |
|---|---|---|
| `ENCRYPTION_MASTER_KEY` | 凭证加密主密钥（**生产必改**，留空将拒绝初始化加密模块） | dev-default |
| `DB_PATH` / `DATA_DIR` | SQLite 数据库与数据目录 | ./data/botsuite.db |
| `WEB_CONSOLE_HOST/PORT` | 控制台监听地址 | 127.0.0.1:8765 |
| `WECHAT_MODE` | simulate \| wechaty \| wework | simulate |
| `TELEGRAM_MODE` | simulate \| botapi | simulate |
| `TG_FORWARD_INTERVAL_SEC` | 单条转发最小间隔（防限流） | 0.3（生产建议 2.0） |
| `TG_FORWARD_MAX_RETRIES` | 失败重试上限（超过转终态 failed） | 3 |
| `TG_FORWARD_BACKOFF_BASE_SEC` | 指数退避基数（2^n 秒） | 30 |
| `TG_DOWNLOAD_CMD` | 外部下载器命令模板（`{url}` `{out_dir}` 占位符） | 空=禁用 |
| `TG_DOWNLOAD_OUT_DIR` | 下载输出目录 | ./downloads |
| `FEISHU_MODE` | simulate \| openapi | simulate |
| `FEISHU_DOMAIN_WARN_DAYS` / `URGENT_DAYS` | 临期/紧急阈值（天） | 30 / 7 |
| `FEISHU_DOMAIN_RENEW_MONTHS` | 标记续费后的顺延周期（月） | 12 |
| `RSS_FETCH_INTERVAL_MIN` | RSS 抓取周期 | 30 |
| `INFRA_STALE_HEARTBEAT_MIN` | 心跳超龄判定（分钟） | 15 |

下载器模板示例：`TG_DOWNLOAD_CMD=yt-dlp -o "{out_dir}/%(title)s.%(ext)s" {url}`

---

## 3. 机器人指令速查

> 以下指令都可以在 Web 控制台里**点按钮完成**（带参数的动作会弹表单），不需要手敲。
> 这里列出原始指令，方便接入真实通道后直接用文字交互。

### 微信（12 个 · 侧重日常/朋友/生活琐事）

| 机器人 | 核心指令 |
|---|---|
| `wx-work-copilot` | 直接粘贴聊天记录自动提取待办（截止时间/优先级）；`待办列表`、`完成 <id>`、`取消 <id>`、`简报 早/晚` |
| `wx-social-crm` | `好友添加 张三 生日05-20 喜好=咖啡,摄影`、`好友 张三`、`借出/归还 张三 <物品> 期限30天`、`备忘 约饭 张三 下周五`、`提醒`（临期生日/逾期借还） |
| `wx-group-radar` | 粘贴批量「发送者: 内容」→ 过滤水贴、话题聚类、共享链接、待回复；`摘要历史`、`摘要 <kw>` |
| `wx-quick-ledger` | `记一笔 午餐 28元` / 直接 `打车 35`、`收入 工资 12000`、`AA 聚餐 200 4人`、`账单 11月`、`往来 张三`、`报表` |
| `wx-file-secretary` | `归档 <路径> [项目=xx]`（预览）/ `归档执行`（真实移动）、`检索 <kw>`、`文件列表`、`归档规则` |
| `wx-life-cron` | `提醒 每天/每周一/每月1号/<日期> <标题>`、`打卡 <标题>`（连击天数）、`顺延 <id> <N天>`、`清单` |
| `wx-habit-coach` | `习惯 早起`、`习惯 跑步 每周3次`、`打卡 早起`（连击+周进度）、`习惯列表`、`习惯 <名称>`（完成率）、`周报` |
| `wx-budget-guard` | `预算 总 3000`、`预算 餐饮 800`、`预算`（执行进度）、`预算分析`（结构+月底预测）、`预算 删 餐饮`；数据直接读记账本 |
| `wx-subscription-keeper` | `订阅 Netflix 68/月 到期12-05`、`订阅列表`、`订阅支出`（年化）、`即将到期 14`、`退订 Netflix` |
| `wx-vehicle-keeper` | `车辆 保养 到期 2027-03-01 周期12月`、`证件 驾照 到期 2028-06-15`、`到期`、`完成 保养`（按周期自动顺延）、`车辆列表/证件列表` |
| `wx-shopping-list` | `清单 买菜`、`加 买菜 西红柿 2斤`、`买 西红柿`（勾选）、`清单列表`、`清空 买菜`、`删清单 买菜` |
| `wx-recipe-book` | `菜谱 番茄炒蛋 食材=番茄,鸡蛋 步骤=打蛋;炒蛋`、`菜谱 番茄`（按名/食材搜）、`今天吃什么`、`做了 番茄炒蛋` |

### Telegram（10 个 · 侧重受限转发/资源收集/效率）

| 机器人 | 核心指令 |
|---|---|
| `tg-restricted-relay` | `预览 [筛选]` / `入队 [筛选]`（筛选：`type=photo,video id=100-200 from=2025-09-01 to=2025-10-31 kw=教程`）、`处理 [N]`、`/status`、`/pause`、`/resume`、`/retry_failed`、`断点恢复`、`本地入队 <目录>`、`下载 <url>`（下载器桥接 dry-run） |
| `tg-omni-collector` | 直接发链接/文章/文件备注 → 自动提取标题/摘要/标签入库；`/list`、`/stats` |
| `tg-deep-search` | `/s <关键词> [tag:xx]` FTS5 全文检索（带高亮片段）、`/tags` |
| `tg-rss-monitor` | `订阅 <url> [关键词1,关键词2]`、`抓取`（去重 + 高优推送）、`退订`、`订阅列表` |
| `tg-infra-watch` | `心跳 <host>`、`告警 <host> <内容> [info/warn/critical]`、`静默 <host> [分钟]`、`/status` |
| `tg-link-toolbox` | `清洗 <url>`（去 utm/fbclid 等跟踪参数）、`提取 <文本>`（批量捞链接）、`短链 <url>`、`展开 <短码>`、`链接统计` |
| `tg-keyword-radar` | `关键词 加 漏洞`、`关键词 删 漏洞`、`关键词 列表`、`雷达 [条数]`（扫全库找命中）、`雷达 全部` |
| `tg-release-watch` | `监控 add owner/repo`、`监控 rm owner/repo`、`监控列表`、`检查更新`（离线用确定性 mock 版本） |
| `tg-media-indexer` | `索引 <目录>`、`索引统计`（类型/占用）、`重复文件`（同大小+头部哈希）、`大文件 10` |
| `tg-form-collector` | `发起 周五聚餐 限10人 截止11-27`、`报名 周五聚餐`、`取消报名 周五聚餐`、`名单 周五聚餐`、`活动列表`、`结束 周五聚餐` |

### 飞书（6 个 · 深度围绕多维表格）

| 机器人 | 核心指令 |
|---|---|
| `feishu-domain-guard` | `录入域名 域名=x.com 注册商=阿里云 到期日期=2027-01-15 续费价格=65`、`巡检`、`域名列表`、`域名 <kw>`、`标记续费/确认续费 <id>`；临期自动推交互卡片，点「标记已续费」按钮回调顺延 12 个月 |
| `feishu-vault-sync` | `录入账号 平台=GitHub 账号=xx 邮箱=x@y.com 分类=开发运维 2FA=验证器App(TOTP) 密码=p@ss`（密码加密存储）、`查账号 <kw>`（脱敏）、`凭证校验 <id> <内容>`（只答匹配与否）、`标记改密/标记停用 <id>` |
| `feishu-bitable-reporter` | `巡检周报`（结构化卡片）、`表格统计` |
| `feishu-contract-guard` | `录入合同 名称=年度运维 对方=XX科技 金额=60000 到期=2027-03-31 负责人=张三`、`合同列表`、`合同巡检`、`合同 <kw>`、`续签 <id> [月数]` |
| `feishu-asset-ledger` | `录入设备 编号=NB-001 名称=MacBook Pro 类型=笔记本 保修=2027-06-01`、`设备列表 [状态]`、`领用/归还/报修/修复/报废 <编号>`、`保修预警` |
| `feishu-oncall-roster` | `排班 张三,李四,王五`（按周轮换）、`今日值班`、`下周值班`、`排班表`（未来 4 周）、`换班 张三 李四` |

### 通用（2 个 · 跨平台）

| 机器人 | 核心指令 |
|---|---|
| `core-help-center` | `帮助`（按平台列出全部能力）、`帮助 <关键词>`、`帮助 <机器人ID>`（完整指令）、`功能清单` |
| `core-omni-search` | `搜 <关键词>`、`搜 <关键词> bot=<机器人ID>`、`搜 <关键词> type=<类型>`、`搜索统计`（各模块收录量排行） |

---

## 4. Web 控制台与可视化配置中心使用说明

打开 <http://127.0.0.1:8765> 后，左侧是深色导航栏：顶部为品牌与搜索框，中间是垂直堆叠的分组块（控制台 / 微信 / Telegram / 飞书 / 通用，每组一个圆角卡片、带条数），底部是环境状态与深色模式开关。**进入任何页面时只展开当前项所在的分组，其余收起**，侧栏始终一屏放得下；每个分组块都可点击标题自由折叠/展开（可以同时展开多个，也可以全部收起）。右侧为浅色工作区，顶部面包屑显示当前所在位置。

> **导航快捷操作**：`Ctrl/⌘ + K` 聚焦侧栏搜索；输入关键词实时过滤机器人（此时所有命中的分组自动展开），`↑ ↓` 选择、`Enter` 直达、`Esc` 退出；`Esc` 同时可关闭弹窗。页面地址带 hash 路由（如 `#/bot/wx-quick-ledger`），刷新或前进后退都会保留当前页面。

### 4.1 页面导览

| 页面 | 用途 |
|---|---|
| **总览**（默认首页） | 三大平台接入状态横幅（绿=可直接体验 / 黄=待配置）、7 张关键指标卡、按「微信 / Telegram / 飞书 / 通用」分组的 30 张机器人卡片：中文名称、一句话功能、运行状态，每张卡片带「开始体验」与齿轮配置入口 |
| **导出包预览** | 解析 Telegram 导出包 → 类型/ID/日期/关键词筛选 → 缺失文件清单 → 一键入队 |
| **转发队列** | 断点续传状态机可视化；可注入「模拟失败率/限流率」演示退避重试，支持暂停/恢复/断点恢复/重试失败/清理已完成 |
| **域名资产表 / 账号资产表** | 多维表格 CRUD：新增/编辑/删除、巡检定级、标记续费卡片回调；账号表全程脱敏展示（宽表横向滚动时首列与操作列自动冻结） |
| **审计日志** | 全部操作留痕（含密码的消息在记录前已自动打码） |
| **设置** | 见下节「设置中心」 |

**界面通用约定**：数据加载时显示骨架屏而非空白；空列表给出下一步操作按钮；所有异步按钮在请求期间转圈并禁用，防止连点；操作结果以右上角轻提示反馈（成功/失败/普通三种）。右下角可随时切换深色模式，选择会记在浏览器本地。

### 4.2 设置中心（正规控制台风格 · 零代码）

- **二级分区导航**：左侧「设置分类」竖排菜单（基础与安全 / 控制台 / 微信接入 / Telegram / 飞书 / 信息源与巡检），**一次只显示一个分区**，不再把 33 项配置全堆在一页；
- **每组一张可折叠卡片**：卡片头显示分区标题与说明，点击右侧箭头或头部任意位置即可折叠/展开；
- **没有原始 JSON、没有裸环境变量**：所有配置项都是中文表单——普通输入框、密码显隐框（👁）、数字步进框、下拉选项、下载器预设模板一键填入；
- 每项都有**一句大白话说明 + 填写示例/获取指引**（如“找 @BotFather 发 /newbot 就能拿到 Token”“表格网址里 table= 后面那串”）；
- 每组内的极少用参数收进默认折叠的「**高级设置**」；
- **改动追踪**：修改任意配置后，对应分区导航上亮起琥珀色小圆点，顶栏显示「N 个分区有未保存的修改」；
- 需要重启才生效的项带橙色「重启生效」角标；**间隔、阈值等 9 个运行参数保存后即时生效**，无需重启；
- 保存前做格式校验（数字范围/下拉选项/URL 格式），出错给大白话提示并在当前分区顶部列出；保存成功弹出「已保存 N 项，其中 X 项已即时生效」；
- 顶部横幅实时显示接入状态（如“当前为本地模拟模式：不需要任何真实 Token，30 个机器人全部功能可直接体验”）；
- 加密主密钥支持「🎲 随机生成」；修改后的配置写入工作区 `.env` 文件，重启后自动加载。

### 4.3 密钥查看与「重启服务」

**密钥回显（👁）**

- 已保存的密钥默认只显示掩码（如 `cli****`），输入框留空 —— 这是为了避免明文出现在页面与抓包里；
- 点输入框右侧的 👁 会**按需**向服务端请求这一项的真实值并填进输入框，再点一次 👇 会立即清空并恢复掩码；
- 只有 `sensitive` 类字段（主密钥、App Secret、Bot Token、企微 Secret 等）允许回显，普通字段（如 App ID）本来就直接显示，调用回显接口会被拒绝（400）；
- 每次查看都会写一条 `config_reveal` 审计（只记字段名，不记内容）。

**重启服务（🔄）**

- 工具栏右侧的「🔄 重启服务」会**重新读取 `.env` 并重建运行时**：机器人实例、数据库连接、调度器全部重来，效果等同重启进程，但 **PID 保持不变**，监听端口也不变；
- 保存配置后如果存在「重启生效」项，该按钮会自动高亮跳动，点一下即可；
- 重启约 0.5 秒完成，页面会显示进度遮罩，检测到新配置加载后自动刷新；
- ⚠️ 两处不会跟着变：`WEB_CONSOLE_HOST` / `WEB_CONSOLE_PORT`（端口固定，改端口需手动重启）；`--fresh` 不会被再次执行（不会重复清库）。

### 4.4 机器人对话页（按钮化操作，不用记指令）

每个机器人下方都是一块**操作面板**，全部指令已做成按钮（30 个机器人共 136 个）：

- **分组展示**：按「记账 / 查询 / 管理 / 录入 / 操作」等语义分组，一眼找到要做的事；
- **无参数动作**：点一下直接执行（如「本月账单」「今日值班」「检查更新」）；
- **带参数动作**：按钮右侧有琥珀色小圆点，点击弹出表单——文本框、数字框、下拉选择、多行文本都有，填完点「执行」自动拼成指令发出去，全程不用打字记语法；
- **可选参数**：表单里带 `*` 的是必填；留空的可选片段会被整段省略，不会拼出「续费价格=」这种残缺指令；
- 少数动作支持**多行输入**（如「粘贴群聊提待办」「收藏笔记」），换行结构会保留；
- 有实际数据变化时，对话下方会出现**一行浅灰脚注**（如「数据 +1 条 ·《合同台账》+1 行」），告诉你这次操作动了什么；纯查询操作不显示，点「不再提示」可永久关闭（记在 localStorage）；
- 输入框仍然保留：熟悉指令的话可以继续直接敲，Enter 发送、Shift+Enter 换行。

> 动作定义在后端 `bots/actions.py`，是**按钮的单一事实来源**。将来接入 Telegram / 飞书真实通道时，同一份定义可直接生成 InlineKeyboard 或交互卡片按钮，不用重写一遍。

### 4.5 响应式与容错

- 适配桌面宽屏与窄屏/手机（≤920px 自动切换为顶部横向导航 + 单列卡片），无横向溢出；
- 所有按钮带即时按压反馈与防连击禁用；接口出错只显示通俗中文（不暴露堆栈）。

### 4.6 平台原生适配（Telegram / 微信）

三个平台的交互习惯差别很大，所以适配方向也不同——不是把同一套 UI 抄三遍。

#### Telegram：命令 + 内联键盘

Telegram 用户习惯 `/命令`，而且聊天窗口支持**贴在消息下方的按钮**（Inline Keyboard）。这两个能力现在都用上了：

- **命令菜单**：每个 TG 机器人声明自己的命令表，导出成 `setMyCommands` 的 payload（`GET /api/telegram/commands`）。接真实通道时把这个结果直接 POST 给 Telegram，用户输入 `/` 就能看到中文命令列表。
- **群聊命令形式**：群里发的是 `/status@my_bot`，会正确剥离 `@机器人名` 后缀再匹配；`@机器人名 /status` 这种前缀形式同样支持。
- **内联键盘**：列表与状态类输出都挂了按钮——队列状态下直接点「处理一批 / 暂停 / 断点恢复」，报名接龙里点「➕ 报名」就占名额（点完立刻返回刷新后的名单），检索结果点「详情」看全文。按钮是 Telegram 原生的 `callback_data`，不是网页按钮。
- **消息长度**：Telegram 单条上限 4096 字符，超长自动分段并标注「(2/5)」。
- **MarkdownV2 转义**：`_ * [ ] ( )` 等敏感字符自动转义——这是接真实通道最常见的 400 报错来源。

#### 微信：口语化输入

微信用户不会为机器人背命令，实际会说「午饭28」「打车花了35」「提醒我明天下午三点交房租」。所以微信侧的重点在**输入侧**：

- **口语化记账**：`午饭28` / `打车花了35` / `晚上吃了火锅200` / `买菜12.5` 直接记一笔账并自动归类；`工资12000` 记为收入；中文数字也认（`午饭二十八`）。
- **口语化提醒**：`提醒我明天下午三点交房租` / `别忘了周五还信用卡` / `记得周一交房租` 自动拆出时间与事项；`每天健身`、`每周一写周报` 可省掉「提醒」二字。
- **礼貌壳剥离**：`帮我查一下好友列表` / `请问看看域名列表` 都能命中对应指令。
- **排版约束**：长列表自动折叠为「前 N 条 + 回复『全部』查看」，避免微信气泡超一屏没法看；输出保持纯文本 + emoji，个人微信与企微两端显示一致。

> 适配逻辑集中在 `bots/telegram/tg_ui.py`、`bots/telegram/tg_base.py`、`bots/wechat/wx_ui.py`、`bots/wechat/wx_base.py`，机器人只调用接口，不各自实现一遍。

### 4.7 全能助手（allbot）与路由层

**双层架构**：**身份**与**功能**解耦。

- **第一层 · 身份**：每个平台一个 allbot，对外只暴露一个 token / 账号。Telegram 里只有一个 @用户名，微信里只有一个身份，飞书里只有一个机器人。
- **第二层 · 功能**：30 个功能模块。allbot 收到一条消息后，由**路由层**判断该交给谁。

用户看到的是「一个什么都会的机器人」，不需要知道背后有 30 个模块。

#### 路由规则（`bots/routes.py`）

所有模块的触发规则集中在这**一个文件**，加模块改规则只动这里。三种模式：

| 模式 | 含义 | 例子 |
|---|---|---|
| `single` | 命中即止，只给一个模块 | 「订阅」→ RSS 订阅监控 |
| `merge` | 多个模块都跑，回复合并 | `/status` → 队列状态 + 主机状态 |
| `guard` | 同关键词由不同模块认时用条件区分 | 「提醒 好友生日」→ 好友档案；「提醒 每天健身」→ 生活提醒 |

原本各模块用 `startswith` 抢指令，存在多组重名（`/status`、`/list`、`/stats`、`/help`、`提醒`、`打卡`、`清单`、`完成`）。在 allbot 下这些会变成「同一个机器人抢指令」，所以路由表用 `merge` + `guard` 表达，而不是简单加前缀。

#### 模块开关与独立 token

每个模块有三种归属方式，互斥：

| 状态 | 怎么配 | 效果 |
|---|---|---|
| 并入 allbot | 默认（开关开、无独立 token） | 共用平台主 token |
| 完全不接入 | 控制台把开关关掉 | 不参与路由，控制台仍可单独测 |
| 独立身份 | 控制台填「独立 token」 | **自动脱离 allbot**，独立 token 单独接入 |

第三条会自动脱离是有原因的：若同时挂在 allbot 和自己的 token 上，同一会话会收到两个机器人的重复回复。

**开关存数据库，保存即生效，不用重启。** 侧栏「模块管理」页按平台分组列出 30 个模块：

- 左侧勾选框 = 开关，勾上就参与 allbot 路由，取消勾选立即生效
- 右侧标签显示当前归属：`接入 allbot` / `已配 token` / `独立身份`
- 「独立 token」按钮可为单个模块配置自己的凭证（如账号密码库需要权限隔离时）
- 顶部三个卡片显示各平台当前接入数量

**独立 token 加密存储**：写入前用 `CryptoBox` 加密为 `ENC:v1:` 密文，数据库里不落明文，拖库也拿不到可直接使用的凭证。

`.env` 仍可作为**首次启动的默认值**（部署时预置一批开关），一旦在控制台改过就以数据库为准：

```env
# 平台主身份（没配时回落到平台原有凭证）
TELEGRAM_ALLBOT_TOKEN=
FEISHU_ALLBOT_APP_ID=
FEISHU_ALLBOT_APP_SECRET=

# 模块开关默认值（不写即启用；控制台改过后以数据库为准）
BOT_ENABLED_wx-quick-ledger=1
BOT_ENABLED_feishu-vault-sync=0

# 模块级独立 token 默认值（填了就脱离 allbot）
BOT_TOKEN_feishu-vault-sync=
```

> 模块名里的连字符换成下划线：`wx-quick-ledger` → `BOT_ENABLED_WX_QUICK_LEDGER`。

#### 控制台里怎么用

总览页顶部新增「全能助手（统一入口）」区块，三个平台各一张卡片：

- 点「开始体验」进入对话页，**不需要记指令**——直接说「午饭28」「心跳 web-01」「域名还有多久到期」
- 每条回复下方会显示 **「路由到：XXX」**，一眼看出这句话被交给了谁
- 点卡片上的放大镜可直接查询路由结果

调试用的接口：

```
GET  /api/allbots               各平台 allbot 信息（成员数、token 是否已配）
POST /api/allbot/message        走完整路由链路发消息
POST /api/allbot/route          只做路由匹配、不执行——排查「这句话该给谁」
GET  /api/module/switches        所有模块的开关与归属状态
POST /api/module/save            保存模块开关 / 独立 token（立即生效）
POST /api/module/reset           恢复为 .env 默认值
```

---

## 5. 飞书多维表格建表字段清单

接入真实飞书时，按以下清单在 Bitable 中建表（字段名须完全一致）。

### 《域名资产表》（feishu-domain-guard）

| 字段 | 类型 | 说明 |
|---|---|---|
| 域名 | 文本 | 必填 |
| 注册商 | 单选 | 阿里云 / 腾讯云 / Cloudflare / Namecheap / GoDaddy / 其他 |
| DNS托管 | 单选 | 阿里云DNS / 腾讯云DNSPod / Cloudflare DNS / 自建 / 其他 |
| 到期日期 | 日期 | 必填，YYYY-MM-DD |
| 剩余天数 | 数字 | 巡检时自动计算（负数=已过期） |
| 预警状态 | 单选 | 正常 / 30天内临期 / 7天内紧急 / 已过期 / 已续费待确认 |
| 自动续费 | 单选 | 开启 / 关闭 |
| 续费价格 | 数字 | 元/年，周报用于年度续费金额预估 |
| 用途与备注 | 文本 | |
| 最后巡检时间 | 日期 | 每次巡检自动刷新 |

预警逻辑：`剩余天数 = 到期日期 - 今天`；`<0 → 已过期`、`≤7 → 7天内紧急`、
`≤30 → 30天内临期`、否则 `正常`。「标记已续费」回调将状态置为
`已续费待确认` 并把到期日期顺延 `FEISHU_DOMAIN_RENEW_MONTHS` 个月；
`确认续费` 后回到 `正常`。

### 《账号资产表》（feishu-vault-sync）

| 字段 | 类型 | 说明 |
|---|---|---|
| 平台/服务名称 | 文本 | 必填 |
| 账号/用户名 | 文本 | 查询展示时脱敏（`oc****ev`） |
| 绑定邮箱 | 邮箱/文本 | 展示时脱敏（`de****@example.com`） |
| 分类标签 | 单选 | 开发运维 / 云服务 / 社交邮箱 / 购物/生活 / 媒体/订阅 / 其他 |
| 登录地址 | 超链接/文本 | 展示时遮蔽路径 |
| 2FA/验证方式 | 单选 | 验证器App(TOTP) / 邮箱验证码 / 短信验证 / 硬件密钥 / 未开启 |
| 加密凭证/密码提示 | 文本(secret) | **入库自动加密为 `ENC:v1:...`，任何回复/日志只显示 `******`** |
| 安全状态 | 单选 | 正常 / 建议改密 / 待补全2FA / 已停用（未开启 2FA 录入时自动标记） |
| 最近修改时间 | 日期 | 写入/更新自动刷新 |
| 备注 | 文本 | |

**安全规则**：密码仅以密文落库；聊天回复、审计日志、Web 控制台 API 均不回
显明文（消息总线层有 `密码=/凭证=` 参数自动遮蔽）；`凭证校验` 指令只回答
匹配与否。

### 《合同台账》（feishu-contract-guard）

| 字段 | 类型 | 说明 |
|---|---|---|
| 合同名称 | 文本 | 必填 |
| 对方单位 | 文本 | |
| 合同类型 | 单选 | 服务 / 采购 / 租赁 / 劳务 / 框架 / 其他 |
| 金额 | 数字 | 元 |
| 到期日期 | 日期 | 必填，YYYY-MM-DD |
| 剩余天数 | 数字 | 巡检时自动计算 |
| 状态 | 单选 | 正常 / 30天内到期 / 7天内紧急 / 已过期 / 已续签待确认 |
| 负责人 | 文本 | |
| 备注 | 文本 | |
| 最后巡检时间 | 日期 | |

### 《设备台账》（feishu-asset-ledger）

| 字段 | 类型 | 说明 |
|---|---|---|
| 设备编号 | 文本 | 必填，如 `NB-001` |
| 设备名称 | 文本 | 必填 |
| 类型 | 单选 | 笔记本 / 台式机 / 显示器 / 手机 / 平板 / 外设 / 网络设备 / 其他 |
| 领用人 | 文本 | 归还时清空 |
| 领用日期 | 日期 | 领用时自动写入 |
| 保修到期 | 日期 | 预警依据 |
| 状态 | 单选 | 在库 / 使用中 / 维修中 / 已报废 |
| 备注 | 文本 | |
| 最后更新 | 日期 | 每次流转自动刷新 |

### 5.4 卡片交互（为什么飞书里要用卡片）

飞书的消息形态里，**卡片（Interactive Card）才是原生体验**——纯文本在群里很
容易淹没，也没有任何可点的东西。所以 6 个飞书机器人的「列表 / 汇总 / 详情」
统一返回卡片，单条操作结果仍用文本（轻量、不刷屏）。

一张典型卡片包含：

```
┌─ 标题栏（按状态着色：红=有风险 / 橙=需关注 / 蓝=常态 / 绿=健康）─┐
│  分栏指标   域名总数 4 ｜ 其中高风险 2                          │
│  ─────────────────────────────────────────                    │
│  状态表格   | 🔴 已过期 | 1 |                                  │
│  ─────────────────────────────────────────                    │
│  折叠面板   ⚠️ 需要处理（3）  ← 默认收起，点开看明细            │
│  按钮       立即巡检 / 只看需处理 / 标记已续费                   │
│  底部注释   统计口径说明                                        │
└────────────────────────────────────────────────────────────────┘
```

对应到 `bots/feishu/cards.py` 的构造器：`fields()` 生成 `column_set`、`table()`
生成 markdown 表格、`collapsible()` 生成 `collapsible_panel`、`button()` 生成
`action` 按钮、`note()` 生成底部小字。**元素命名与飞书 schema 2.0 一致**，接入
真实通道时可以直接把同一份 JSON 交给 `im/v1/messages` 发送。

按钮回调统一走 `bot.handle_callback(value)`，目前支持：

| 按钮 | 机器人 | 效果 |
|---|---|---|
| 标记已续费 | 域名管家 | 到期日顺延 12 个月，状态转「已续费待确认」 |
| 续签 6/12 个月 | 合同管家 | 顺延到期日，返回更新后的详情卡片 |
| 标记改密 / 标记停用 | 账号记录员 | 更新安全状态并刷新卡片 |
| 归还 / 报修 / 报废 | 设备台账 | 状态流转，返回刷新后的台账 |
| 只看需处理 | 域名/合同/账号 | 过滤出风险项，避免翻长列表 |
| 保修预警 | 设备台账 | 90 天内保修到期清单 |
| 合同巡检 / 立即巡检 | 合同/域名 | 重算剩余天数与状态 |

**群聊 @ 处理**：飞书群里 @ 机器人后，事件文本是 `@_user_1 帮助`。真实通道接入
时先调用 `core.utils.strip_mention()` 剥掉提及占位符，否则所有指令匹配都会因为
前缀而失败（同样适配 Telegram 的 `@botname` 与企业微信的 `@应用名`）。

---

## 6. 导出包转发流程（tg-restricted-relay）
```
Telegram Desktop 导出受限频道
  （聊天记录 → 导出 → 机器可读 JSON，得到 result.json + files/）
        │
        ▼
① 解析     export_parser.parse()
           提取消息 ID/日期/文本/媒体类型/相对路径；检测文件是否真实存在
        │
        ▼
② 筛选     预览 [type=photo,video id=100-200 from=... to=... kw=教程]
           输出：命中数量、类型分布、缺失文件清单预览
        │
        ▼
③ 入队     入队 [筛选]  →  relay_jobs 表（status=pending，媒体缺失标记 media_exists=0）
        │
        ▼
④ 发送     处理 [N]  →  状态机逐条流转：
             pending → processing → done（成功）
                                   ├→ pending（FLOOD_WAIT/失败：退避 next_retry_at）
                                   ├→ failed（超过 max_retries，终态）
                                   └→ skipped（媒体缺失，终态）
           单条间隔 TG_FORWARD_INTERVAL_SEC 限流；断点/暂停持久化于 SQLite
        │
        ▼
⑤ 控制     /status、/pause、/resume、/retry_failed、断点恢复、清空队列
```

- **断点续传**：进程重启后 `断点恢复` 把遗留 `processing` 复位为 `pending`
  继续发送（Web 控制台「🧩 断点恢复」按钮）。
- **入队去重**：按 `(source, msg_id)` 判重，同一个导出包重复点「入队」不会产生
  重复任务，也不会重复转发到真实频道；本地目录文件（无 msg_id）不参与去重。
- **历史清理**：`🧹 清理已完成` 删除 `done`/`skipped` 终态任务，避免队列表
  随使用无限增长（`pending`/`failed` 不受影响）。
- **防限流**：发送器抛出 `FLOOD_WAIT(n)`（模拟 Telegram 429）时自动把任务
  推迟到 `now + n` 秒；连续限流超 10 次转 failed。单条之间的
  `TG_FORWARD_INTERVAL_SEC` 严格生效（旧版误把等待截断到 0.5 秒，会绕过限流）。
- **外部下载器桥接**：`下载 <url>` 按模板生成命令（沙盒 dry-run）；下载产物
  可用 `本地入队 <目录>` 批量扫描媒体文件入队。
- **测试样例包**：`samples/export_package/`（13 条消息、9 个媒体文件、3 个
  故意缺失）由 `samples/make_sample_export.py` 生成，可自定义后用
  `SAMPLE_EXPORT_DIR` 环境变量指向自己的导出包。

Web 控制台「📦 导出包预览」「🚚 转发队列」两个面板可视化以上全流程，支持
注入模拟失败率/限流率演示退避与重试。

---

## 7. 接入真实通道的步骤

### 7.1 Telegram（Bot API）—— 已实现，长轮询

代码在 `bots/telegram/tg_channel.py`，**纯标准库 urllib，零第三方依赖**。

**为什么用长轮询而不是 Webhook**

| 方式 | 要求 | 延迟 |
|---|---|---|
| Webhook | **公网 IP + 有效 HTTPS 证书**，端口仅限 443/80/88/8443 | 实时 |
| 长轮询 | 只要能出网 | 1~2 秒 |

本项目跑在个人电脑/内网服务器，没有公网入口，也不该为此申请域名和证书。
所以选长轮询：**不需要入网、不需要备案、不需要 SSL**。

**Step 1 · 拿 token**

Telegram 里找 `@BotFather` → `/newbot` → 拿到形如 `123456789:AAH...` 的 token。

**Step 2 · 写配置**

```env
TELEGRAM_MODE=botapi
TELEGRAM_ALLBOT_TOKEN=123456789:AAH...
```

**Step 3 · 确认能连通 Telegram**

国内直连 `api.telegram.org` 通常不通（DNS 污染/连接重置）。两条路：

```env
# 路线 A：本机或服务器配代理（urllib 会自动读环境变量）
HTTPS_PROXY=http://127.0.0.1:7890

# 路线 B：自建反向代理
TELEGRAM_API_BASE=https://tg.你的域名.com
```

> ⚠️ **不要用公共第三方反代。** 那等于把 bot token 交给对方，
> 对方可以冒充你的机器人、读取全部消息。要么自建，要么别用。

**Step 4 · 启动并验证**

```bash
python start.py
```

打开控制台 → 设置页会看到 **Telegram 连接** 区块，或直接访问：

```
GET /api/telegram/connection   通道状态
GET /api/telegram/test         真实调 getMe 验证 token 与网络
```

**排查对照表**

| 现象 | 原因 | 处理 |
|---|---|---|
| `409 Conflict` | 同一 token 有另一个消费者 | 确认没重复启动；取消 webhook |
| `401 Unauthorized` | token 抄错或被 revoke | BotFather 重新生成 |
| 网络错误 / Tunnel 502 | 连不上 api.telegram.org | 配代理或自建反代 |
| 机器人不响应 | 通道没起或 offset 卡住 | 看诊断页的 `polling` 与日志 |
| 按钮一直转圈 | `answerCallbackQuery` 没发 | 已内置必答，若仍出现请查日志 |

**能力范围**

- ✅ 文本消息、指令（含群聊 `/status@bot` 形式）、内联键盘点击
- ✅ 4096 字符自动分段（只有末段挂按钮）
- ✅ 429 限流自动退避（读 `retry_after`）
- ✅ 启动时上传命令菜单（`setMyCommands`，按 allbot 成员合并去重）
- ⚠️ 图片/文件暂不支持（收到会明确回提示，不静默丢弃）

**发送策略：默认不设 parse_mode**

机器人输出里满是 `* _ [ ] ( )`，一旦启用 MarkdownV2 又漏转义，整条消息会
400 报 `can't parse entities` —— 这是接 TG 最高频的线上故障。宁可少点粗体，
也不要消息发不出去。

**多实例限制**

一个 token 只能被一个进程长轮询。要同时跑多个机器人，只能在同一个进程里
用 allbot 路由（本项目的做法），不要起两个 `start.py`。

### 7.2 飞书（开放平台）—— 已实现，用官方 SDK

飞书通道用**官方 SDK**（`lark-oapi`）实现，代码在
`bots/feishu/feishu_channel.py`。接的是 **WS 长连接**，不需要公网 IP、
不需要 Nginx、不需要 HTTPS 证书。

**Step 1 · 装官方 SDK**

```bash
pip install lark-oapi
```

**Step 2 · 创建应用并开权限**

[开放平台](https://open.feishu.cn) 创建企业自建应用，取得
`FEISHU_APP_ID/FEISHU_APP_SECRET`，开通：

- **机器人** 能力（必须，否则收不到消息）
- **消息与群组** 权限（读消息、发消息）
- **多维表格** 权限（读写台账）
- **获取与发送事件**（订阅 `im.message.receive_v1` 与 `card.action.trigger`）

**Step 3 · 配置事件订阅为长连接**

飞书后台 →「事件与回调」→「事件配置」→「订阅方式」→ 选
**「使用长连接接收事件」**（不是「将事件发送至开发者服务器」）。

> ⚠️ 这里选错是「后台一直显示连接失败」的头号原因。
> 长连接模式下飞书**主动连你**，所以你的程序必须正在运行。

**Step 4 · 写配置**

```env
FEISHU_MODE=openapi
FEISHU_APP_ID=cli_xxxxxxxx
FEISHU_APP_SECRET=xxxxxxxx
FEISHU_BITABLE_APP_TOKEN=bascnxxxxxxxx   # 多维表格 app_token
FEISHU_DOMAIN_TABLE_ID=tblxxxxxxxx       # 域名表 table_id
FEISHU_VAULT_TABLE_ID=tblxxxxxxxx        # 账号表 table_id
```

**Step 5 · 启动并验证**

```bash
python start.py
```

打开控制台 → 设置页，会看到**飞书连接诊断**区块：

```
飞书连接状态                      [测试连接]
飞书长连接已建立，机器人在线
接入方式   真实接入（openapi）
官方 SDK   已安装 lark-oapi
App ID     已填写
长连接     已建立
机器人     All-in-one-BOT
```

飞书后台的「事件配置」此时应显示**连接成功**。

**排查对照表**

| 现象 | 原因 | 处理 |
|---|---|---|
| 后台显示「连接失败」 | 程序没在跑，或没选长连接 | 启动 `start.py`；后台选「使用长连接接收事件」 |
| 后台显示连接成功但机器人不回 | 权限没开 | 补「机器人」与「消息与群组」权限 |
| 提示 App ID 无效 | 复制错了 | 核对「凭证与基础信息」里的 App ID |
| 提示 App Secret 无效 | 复制错了 | 重新复制 App Secret（注意尾部空格） |
| 提示未安装 SDK | 依赖缺失 | `pip install lark-oapi` |
| 机器人在线但群里不响应 | 没订阅消息事件 | 补订 `im.message.receive_v1` |

**工作原理**

```
飞书消息事件
   → 官方 SDK 收到（已剥离 @机器人 提及）
   → 走 allbot 路由层（自动判断该交给哪个模块）
   → 模块产出 Outbound（文本 / 卡片）
   → 官方 SDK 发回（卡片按 schema 2.0 → interactive 转换）
```

卡片按钮点击走 `card_action` 事件，同样经路由层回到对应模块的
`handle_callback(value)`。

**多维表格（已实现）**

真实多维表格引擎在 `bots/feishu/openapi_bitable.py`，与本地仿真引擎
**同接口**，`FEISHU_MODE=openapi` 时自动切换，5 个台账机器人的代码不感知差异。

**开启步骤**

1. 飞书后台 →「权限管理」→ 添加多维表格权限（**三选一**）：
   - `bitable:app` （读写，推荐）
   - `bitable:app:readonly`（只读）
   - `base:table:read`（只读表结构）
2. **重新发布应用**（改权限后必须发布，否则不生效）
3. 从多维表格 URL 里取 `app_token`：
   `https://xxx.feishu.cn/base/bascnXXXXXX?table=tblYYYYYY`
                                    └─ app_token ─┘      └─ table_id ┘
4. 写进 `.env`：

```env
FEISHU_BITABLE_APP_TOKEN=bascnXXXXXX
FEISHU_DOMAIN_TABLE_ID=tblYYYYYY
FEISHU_VAULT_TABLE_ID=tblZZZZZZ
FEISHU_CONTRACT_TABLE_ID=tblAAAAAA
FEISHU_ASSET_TABLE_ID=tblBBBBBB
```

> 不配 `TABLE_ID` 也可以——引擎会按表名（《域名资产表》）自动查找，
> 查到后缓存。但如果表名改过，建议显式配置。

5. 重启后到设置页看「飞书连接诊断 → 多维表格」：

```
多维表格
真实表格   已连接真实多维表格，4/4 张表可访问
域名资产表  可访问（9 个字段）
账号资产表  可访问（11 个字段）
```

**常见问题**

| 现象 | 原因 | 处理 |
|---|---|---|
| 提示「应用未开通多维表格权限」 | 没开 bitable 权限或没重新发布 | 加权限 → 发布应用 → 重启 |
| 提示「找不到名为 XX 的表」 | 表名不一致 | 配 `FEISHU_*_TABLE_ID`，或把飞书表改成同名 |
| 提示「app_token 无效」 | 复制错或复制了整条 URL | 只取 `bascn` 开头那段 |
| 日期差一天 | 时区问题 | 引擎按本地时区转换，服务器时区需为 Asia/Shanghai |

**字段值会自动转换**（机器人只看到朴素值）：

| 本地 | 飞书 |
|---|---|
| `"2026-12-01"` | 毫秒时间戳 `1796054400000` |
| `"正常"` | `{"text":"正常","id":"opt1"}` |
| `"a,b"` | `["a","b"]` |
| `"https://x.com"` | `{"text":"...","link":"https://x.com"}` |

### 7.3 微信
- **企业微信（推荐，合规）**：`WECHAT_MODE=wework`，配置
  `WEWORK_CORP_ID/AGENT_ID/SECRET`，回调模式接收消息 → `Incoming`，
  回复走应用消息 API；指令层无需任何改动。
- **wechaty 生态**：`WECHAT_MODE=wechaty` + `WECHATY_TOKEN`，经
  Gateway（HTTP/WS）桥接；个人微信协议存在封号风险，仅供个人 experimentation。
- 全部 6 个微信机器人的指令解析与数据层在三种模式下完全一致。

### 7.4 安全清单（接入真实通道前必做）
- [ ] 更换 `ENCRYPTION_MASTER_KEY` 为强随机值（已有密文需重新加密迁移）；
- [ ] `TG_FORWARD_INTERVAL_SEC` 调至 ≥2.0；
- [ ] 为各 Bot 增加用户/群白名单校验；
- [ ] `data/` 目录纳入备份；`.env` 不入库（已含在建议的 .gitignore）；
- [ ] 安装提交前密钥拦截钩子（见 7.5）。

### 7.5 提交前密钥拦截（强烈建议）

GitHub 的 Secret scanning 只对**公开**仓库免费，私有化后需要付费 GHAS。
所以本仓库在本地补了一道：`git commit` 时扫描暂存区，发现密钥或敏感文件
直接拒绝提交。

**安装（每台机器只需一次）**

```bash
python scripts/install_git_hooks.py
```

`.git/hooks/` 不在版本控制里，所以换机器或重新 clone 后要重装一次。
规则本身在 `scripts/secret_guard.py`（进仓库），钩子只是调用它。

**拦什么**

| 类型 | 例子 |
|---|---|
| 文件名 | `.env` / `.env.local` / `*.db` / `*.key` / `*.pem` / `id_rsa`（`.pub` 公钥放行） |
| 飞书 App ID | `cli_` + 16 位以上 |
| Telegram Bot Token | `123456789:AAHdqTcv...` |
| GitHub Token | `ghp_` / `gho_` / `ghs_` |
| OpenAI Key | `sk-...` |
| AWS / Google / Slack | `AKIA...` / `AIza...` / `xoxb-...` |
| PEM 私钥块 | `-----BEGIN ... PRIVATE KEY-----` |

**放行什么**（这条设计和拦截同等重要）

误报一次，人就会用 `--no-verify` 永久绕过，防护等于失效。所以：

- `.env.example` / `.env.sample` / `.env.template` 放行
- 含 `example` / `xxxx` / `change-me` / `your-` 等占位特征的字符串放行
- `tests/`、`samples/`、`scripts/` 下的真值降级为**警告**不阻断（夹具需要真格式）

**手动扫描**

```bash
python scripts/secret_guard.py            # 扫暂存区（钩子用）
python scripts/secret_guard.py --all      # 扫全部已跟踪文件
python scripts/secret_guard.py --path a.py b.js
```

**卸载**

```bash
python scripts/install_git_hooks.py --uninstall
```

> ⚠️ 不要用 `git commit --no-verify` 绕过。真遇到误报，改
> `scripts/secret_guard.py` 的白名单，让规则变准，而不是关掉它。

---

## 8. 测试与验收

```
python run_all_tests.py            # 330/330 通过
```

覆盖：核心库（FTS 中文检索/加密防篡改/队列状态机/多线程并发读/入队去重/排序与
筛选注入防护）、导出包解析与缺失检测、5 个 Telegram 机器人集成、Bitable 字段
校验与预警边界（-1/0/7/8/30/31 天）、续费卡片回调、加密脱敏与「审计日志零明文」
专项、密钥回显权限边界、6 个微信机器人、Web API HTTP 集成测试（含全链路：入队→
失败退避→重试→断点恢复→暂停恢复）、**第五批 16 个机器人**（习惯连击/预算超支/
订阅年化/到期顺延/购物清单/菜谱、链接清洗/关键词扫描/版本检查/媒体去重/报名限流、
合同预警/设备流转/排班换班、帮助中心与全局搜索），共 31 个专项用例。

**测试不依赖系统日期**：所有涉及「距今 N 天」的用例都用 `date.today()` 推算
相对日期，不会因为换一天跑就变红（历史版本曾硬编码 `2026-12-01`，已修正）。

**测试不碰你的真实配置**：`tests/__init__.py` 会把工作区 `.env` 提供的变量从
测试进程环境中摘掉，写配置的用例则使用临时 `.env` 文件。跑测试既不会被你已
保存的配置影响结果，也不会反过来改写它。

浏览器验收记录见 `PROGRESS.md` 第 6 节。

## 9. 常见问题

- **中文搜索无结果？** 本项目对 CJK 做了双字切分索引，≥2 字走 FTS5 短语精
  确匹配，单字自动 LIKE 兜底，无需额外配置。
- **加密方案是什么？** 标准库实现的 PBKDF2-HMAC-SHA256 密钥派生 +
  HMAC-CTR 流加密 + Encrypt-then-MAC（`ENC:v1:` 前缀）。接口与 AES-GCM
  一致，生产可直接替换为 `cryptography` 库实现。
- **端口被占用？** `python start.py --port 9000`。
- **重置演示数据？** `python start.py --fresh`。

---

## 10. 部署到服务器（可选）

先说结论：**这是本地工具，90% 的情况不需要服务器。** 只有下面三种需求才值得搬：

| 需求 | 说明 |
|---|---|
| 多设备访问 | 想在手机 / 另一台电脑上打开，而本机不常开 |
| 7×24 挂着跑 | 定时任务、心跳监控这类要一直在线 |
| 接真实平台通道 | 飞书/Telegram 长连接需要一台常开机器收消息 |

### 10.1 三个方案怎么选

| 方案 | 适用场景 | 安全性 | 改动量 |
|---|---|---|---|
| **A. SSH 隧道** | 个人偶尔远程看一眼 | 最高（不新增任何监听） | 服务器零改动 |
| **B. 组网（Tailscale / ZeroTier）** | 家里、小团队固定几台设备 | 高（只有网内设备可达） | 改一个环境变量 |
| **C. 云服务器 + 反向代理** | 要给别人用、要域名和 HTTPS | 中（**必须自己加认证**） | 改环境变量 + Nginx/Caddy |

**关键前提**：控制台**没有登录鉴权**，任何能打开页面的人都能操作机器人和改配置。
所以除非你走 A 或 B（网络层已经隔离），否则**一定不能在公网裸奔**。

### 10.2 方案 A：SSH 隧道（最推荐先试）

服务器上什么都不用改，服务照旧监听 `127.0.0.1`，通过 SSH 把它"拉"到本地：

```bash
# 在你自己的电脑上执行（server 换成你的服务器地址）
ssh -L 8765:127.0.0.1:8765 user@server
```

保持这个 SSH 连接不断，然后本地浏览器打开 <http://127.0.0.1:8765>。
断开 SSH 即失效，外网完全看不到这个端口。

### 10.3 方案 B：组网访问

服务器和你的设备都加入同一个虚拟局域网（Tailscale 最省事），然后把控制台绑到虚拟网卡：

```bash
# 服务器上的 .env
WEB_CONSOLE_HOST=0.0.0.0        # 或直接填 tailscale 分配的 100.x.x.x
```

之后用 `http://<服务器虚拟IP>:8765` 访问，只有加入同一网络的设备能连。启动时控制台会打印
`⚠ 已监听 0.0.0.0：控制台没有登录鉴权，请勿直接暴露公网`，这是提醒，不是错误。

### 10.4 方案 C：云服务器 + 反向代理

以 Ubuntu 22.04 / 24.04 为例。

**① 拉代码**（`data/`、`.env` 在 .gitignore 里，需单独拷贝）

```bash
sudo mkdir -p /opt/botsuite && sudo chown $USER /opt/botsuite
git clone https://github.com/<你的账号>/bots.git /opt/botsuite
cd /opt/botsuite
```

**② 准备 Python**：Linux 上**不要**用仓库里的 `.runtime/`（那是 Windows 便携版），
直接装系统 Python 3.10+：

```bash
python3 --version          # 需 ≥ 3.10
python3 -c "import sqlite3; print(sqlite3.sqlite_version)"   # 需支持 FTS5
pip3 install -r requirements.txt   # 仅在接真实飞书通道时需要
```

**③ 配置**：`.env` 里让服务只监听回环，由反向代理对外

```ini
WEB_CONSOLE_HOST=127.0.0.1
WEB_CONSOLE_PORT=8765
```

**④ 用 systemd 托管**（避免 SSH 断开就停）：`/etc/systemd/system/botsuite.service`

```ini
[Unit]
Description=Bot Suite Console
After=network.target

[Service]
Type=simple
User=botuser
WorkingDirectory=/opt/botsuite
Environment=PYTHONUTF8=1
ExecStart=/usr/bin/python3 /opt/botsuite/start.py
Restart=always
RestartSec=3
KillSignal=SIGINT

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now botsuite
sudo systemctl status botsuite
```

`KillSignal=SIGINT` 很重要：`start.py` 靠捕获中断来优雅关闭 SQLite 连接。

**⑤ 反向代理 + 密码**（Nginx）

```bash
sudo apt install nginx apache2-utils
sudo htpasswd -c /etc/nginx/.htpasswd admin    # 设置访问密码
```

`/etc/nginx/sites-available/botsuite`：

```nginx
server {
    listen 80;
    server_name bot.example.com;

    auth_basic "Bot Console";
    auth_basic_user_file /etc/nginx/.htpasswd;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;          # 长轮询/流式响应不被缓冲
        proxy_read_timeout 300s;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/botsuite /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d bot.example.com        # 上 HTTPS（强烈建议）
```

**⑥ 防火墙**：只放行 80/443，8765 不对公网开放

```bash
sudo ufw allow 80,443/tcp && sudo ufw enable
```

### 10.5 安全清单（部署前逐条对照）

- [ ] 控制台**没有登录态**，公网入口必须套 Basic Auth 或 OAuth 网关
- [ ] 全站 HTTPS，否则密码和业务数据明文过网
- [ ] 8765 端口不要对公网开放（只让反代访问 `127.0.0.1`）
- [ ] 用非 root 用户运行（上面 unit 里的 `botuser`）
- [ ] `.env` 权限收紧：`chmod 600 .env`（里面可能有平台密钥）
- [ ] `data/botsuite.db` 定期备份（SQLite 单文件，直接 `cp` 即可，建议加 cron）
- [ ] 不要把 `.runtime/` 一起传（Windows 专用，白占 60MB）

### 10.6 数据迁移

从本地搬到服务器（或反向迁移），只需要两个东西：

```bash
scp data/botsuite.db  user@server:/opt/botsuite/data/
scp .env              user@server:/opt/botsuite/.env
```

`data/botsuite.db-wal` / `-shm` 是 SQLite 的临时文件，**停服后再拷主库**即可，
或连它们一起拷也不会出错。
