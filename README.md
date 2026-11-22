# 统一底座微信 / Telegram / 飞书三平台全能机器人套件

一套覆盖 **微信、Telegram、飞书** 三大平台的 14 个机器人，共享统一底座
（SQLite + FTS5 全文检索、加密/脱敏模块、本地仿真通道）。**无需任何真实
平台 Token 或外网环境**即可全量跑通、测试与验收；需要时按本文档步骤切换到
真实通道。

```
快速开始
    python start.py --fresh        # 首次运行（重建演示数据）
    # 打开 http://127.0.0.1:8765

全量测试（107 用例）
    python run_all_tests.py
```

> 运行环境：Python 3.12（纯标准库，零第三方依赖）。本仓库自带便携版解释器
> `.runtime/python-embed/`（Windows），若本机已有 Python ≥3.10 也可直接使用。
> Windows 控制台建议设置 `PYTHONUTF8=1`。

---

## 1. 目录结构

```
bot/
├── start.py                    # 一键启动：灌演示数据 + Web 控制台
├── run_all_tests.py            # 全量测试运行器（107 用例）
├── bootstrap.py                # sys.path 引导 + .env 加载
├── runtime_context.py          # 统一运行时上下文（DB/总线/14 机器人/调度器）
├── seed.py                     # 演示数据灌入（幂等）
├── console_loader.py           # 加载 web-console（目录名含连字符）
├── .env.example                # 环境变量模板（复制为 .env）
├── PROGRESS.md                 # 构建进度与验收记录
│
├── packages/core/              # ★ 共享底座
│   └── core/
│       ├── db.py               # SQLite(WAL) + FTS5 + KV + 审计（中文双字切分检索）
│       ├── crypto.py           # ENC:v1 加密（PBKDF2 + HMAC-CTR + MAC）与脱敏
│       ├── bus.py              # 统一消息总线 + 本地仿真通道 + 卡片回调 + 审计脱敏
│       ├── queue.py            # 断点续传转发队列状态机（限流/FLOOD_WAIT 退避）
│       ├── scheduler.py        # 定时任务注册表
│       ├── config.py           # 环境配置读取
│       └── utils.py            # 中文日期/金额/优先级/关键词/水贴识别
│
├── bots/
│   ├── wechat/                 # ★ 微信 6 机器人（日常/朋友/生活琐事）
│   │   ├── wx_work_copilot.py      # 工作待办提取 + 早晚简报
│   │   ├── wx_social_crm.py        # 好友档案/生日/借还/约饭备忘
│   │   ├── wx_group_radar.py       # 群聊摘要雷达（水贴过滤/话题聚类）
│   │   ├── wx_quick_ledger.py      # 自然语言记账/AA 分账/月度报表
│   │   ├── wx_file_secretary.py    # 文件重命名归档/分类索引/检索
│   │   └── wx_life_cron.py         # 周期/一次性提醒 + 打卡 + 顺延
│   ├── telegram/               # ★ Telegram 5 机器人（受限转发/资源/检索）
│   │   ├── tg_restricted_relay.py  # 受限频道与导出包批量转发器
│   │   ├── tg_omni_collector.py    # 链接/文章/文件收集入库
│   │   ├── tg_deep_search.py       # /s FTS5 全文检索 + 标签过滤
│   │   ├── tg_rss_monitor.py       # RSS 订阅 + 关键词过滤 + 高优推送
│   │   ├── tg_infra_watch.py       # 心跳接收/告警/静默/巡检
│   │   ├── export_parser.py        # Telegram 导出包 result.json 解析器
│   │   └── download_bridge.py      # 外部下载器命令模板桥接
│   └── feishu/                 # ★ 飞书 3 机器人（多维表格强规范联动）
│       ├── bitable.py              # 本地 Bitable 仿真引擎（字段校验/CRUD）
│       ├── cards.py                # 交互卡片构造器（schema 2.0 仿真）
│       ├── feishu_domain_guard.py  # 《域名资产表》管家（临期预警/续费回调）
│       ├── feishu_vault_sync.py    # 《账号资产表》安全记录员（加密/脱敏）
│       └── feishu_bitable_reporter.py  # 台账巡检周报统计官
│
├── apps/web-console/           # ★ 本地可视化联调控制台
│   ├── server.py               # stdlib HTTP 服务（REST API + 静态托管）
│   └── static/                 # 现代浅色前端（总览卡片/机器人对话/队列/表格/审计/可视化配置中心）
│
├── samples/
│   ├── make_sample_export.py   # 生成测试导出包（含缺失文件样本）
│   └── export_package/         # result.json + files/（3 个故意缺失）
│
├── tests/                      # 107 个自动化用例（unittest）
│   ├── test_core_db.py / test_core_crypto.py / test_core_queue.py
│   ├── test_export_parser.py / test_telegram_bots.py
│   ├── test_feishu_bots.py / test_wechat_bots.py / test_web_api.py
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

### 微信（6 个 · 侧重日常/朋友/生活琐事）

| 机器人 | 核心指令 |
|---|---|
| `wx-work-copilot` | 直接粘贴聊天记录自动提取待办（截止时间/优先级）；`待办列表`、`完成 <id>`、`取消 <id>`、`简报 早/晚` |
| `wx-social-crm` | `好友添加 张三 生日05-20 喜好=咖啡,摄影`、`好友 张三`、`借出/归还 张三 <物品> 期限30天`、`备忘 约饭 张三 下周五`、`提醒`（临期生日/逾期借还） |
| `wx-group-radar` | 粘贴批量「发送者: 内容」→ 过滤水贴、话题聚类、共享链接、待回复；`摘要历史`、`摘要 <kw>` |
| `wx-quick-ledger` | `记一笔 午餐 28元` / 直接 `打车 35`、`收入 工资 12000`、`AA 聚餐 200 4人`、`账单 11月`、`往来 张三`、`报表` |
| `wx-file-secretary` | `归档 <路径> [项目=xx]`（预览）/ `归档执行`（真实移动）、`检索 <kw>`、`文件列表`、`归档规则` |
| `wx-life-cron` | `提醒 每天/每周一/每月1号/<日期> <标题>`、`打卡 <标题>`（连击天数）、`顺延 <id> <N天>`、`清单` |

### Telegram（5 个 · 侧重受限转发/资源收集/深度检索）

| 机器人 | 核心指令 |
|---|---|
| `tg-restricted-relay` | `预览 [筛选]` / `入队 [筛选]`（筛选：`type=photo,video id=100-200 from=2025-09-01 to=2025-10-31 kw=教程`）、`处理 [N]`、`/status`、`/pause`、`/resume`、`/retry_failed`、`断点恢复`、`本地入队 <目录>`、`下载 <url>`（下载器桥接 dry-run） |
| `tg-omni-collector` | 直接发链接/文章/文件备注 → 自动提取标题/摘要/标签入库；`/list`、`/stats` |
| `tg-deep-search` | `/s <关键词> [tag:xx]` FTS5 全文检索（带高亮片段）、`/tags` |
| `tg-rss-monitor` | `订阅 <url> [关键词1,关键词2]`、`抓取`（去重 + 高优推送）、`退订`、`订阅列表` |
| `tg-infra-watch` | `心跳 <host>`、`告警 <host> <内容> [info/warn/critical]`、`静默 <host> [分钟]`、`/status` |

### 飞书（3 个 · 深度围绕多维表格）

| 机器人 | 核心指令 |
|---|---|
| `feishu-domain-guard` | `录入域名 域名=x.com 注册商=阿里云 到期日期=2027-01-15 续费价格=65`、`巡检`、`域名列表`、`域名 <kw>`、`标记续费/确认续费 <id>`；临期自动推交互卡片，点「标记已续费」按钮回调顺延 12 个月 |
| `feishu-vault-sync` | `录入账号 平台=GitHub 账号=xx 邮箱=x@y.com 分类=开发运维 2FA=验证器App(TOTP) 密码=p@ss`（密码加密存储）、`查账号 <kw>`（脱敏）、`凭证校验 <id> <内容>`（只答匹配与否）、`标记改密/标记停用 <id>` |
| `feishu-bitable-reporter` | `巡检周报`（结构化卡片）、`表格统计` |

---

## 4. Web 控制台与可视化配置中心使用说明

打开 <http://127.0.0.1:8765> 后，左侧导航分三组：**控制台**（总览 + 功能面板）、**机器人**（14 个入口）、可从机器人卡片一键直达。

### 4.1 页面导览

| 页面 | 用途 |
|---|---|
| **🏠 总览**（默认首页） | 三大平台接入状态横幅（绿=可直接体验 / 黄=待配置）、关键数据统计、14 张机器人卡片：中文名称、一句话功能、运行/模拟状态，每张卡片带「🚀 立即体验」与「⚙️ 配置」快捷入口 |
| **📦 导出包预览** | 解析 Telegram 导出包 → 类型/ID/日期/关键词筛选 → 缺失文件清单 → 一键入队 |
| **🚚 转发队列** | 断点续传状态机可视化；可注入「模拟失败率/限流率」演示退避重试，支持暂停/恢复/断点恢复/重试失败 |
| **🌐 域名资产表 / 🔐 账号资产表** | 多维表格 CRUD：新增/编辑/删除、巡检定级、标记续费卡片回调；账号表全程脱敏展示 |
| **📜 审计日志** | 全部操作留痕（含密码的消息在记录前已自动打码） |
| **⚙️ 设置** | 见下节「设置中心」 |

### 4.2 设置中心（正规控制台风格 · 零代码）

- **二级分区导航**：左侧「设置分类」竖排菜单（基础与安全 / 控制台 / 微信接入 / Telegram / 飞书 / 信息源与巡检），**一次只显示一个分区**，不再把 33 项配置全堆在一页；
- **每组一张可折叠卡片**：卡片头显示分区标题与说明，点击右侧箭头或头部任意位置即可折叠/展开；
- **没有原始 JSON、没有裸环境变量**：所有配置项都是中文表单——普通输入框、密码显隐框（👁）、数字步进框、下拉选项、下载器预设模板一键填入；
- 每项都有**一句大白话说明 + 填写示例/获取指引**（如“找 @BotFather 发 /newbot 就能拿到 Token”“表格网址里 table= 后面那串”）；
- 每组内的极少用参数收进默认折叠的「**高级设置**」；
- **改动追踪**：修改任意配置后，对应分区导航上亮起琥珀色小圆点，顶栏显示「N 个分区有未保存的修改」；
- 需要重启才生效的项带橙色「重启生效」角标；**间隔、阈值等 9 个运行参数保存后即时生效**，无需重启；
- 保存前做格式校验（数字范围/下拉选项/URL 格式），出错给大白话提示并在当前分区顶部列出；保存成功弹出「已保存 N 项，其中 X 项已即时生效」；
- 顶部横幅实时显示接入状态（如“当前为本地模拟模式：不需要任何真实 Token，14 个机器人全部功能可直接体验”）；
- 加密主密钥支持「🎲 随机生成」；修改后的配置写入工作区 `.env` 文件，重启后自动加载。

### 4.3 机器人对话页（零门槛测试）

- **⚡ 一键试一试**：每个机器人预置 2~4 条示例消息（覆盖常用指令与自然语言场景），点一下即自动发送并看到完整处理结果；
- **⌨️ 常用指令**：高频指令一键发送；
- 每次操作后自动展示「🧩 本次操作引起的数据变化」拆解条：新增了几条记录、队列变化多少、表格增删几行——一眼看懂机器人干了什么；
- 输入框 Enter 发送（Shift+Enter 换行），发送按钮防连击，出错显示通俗中文提示。

### 4.4 响应式与容错

- 适配桌面宽屏与窄屏/手机（≤920px 自动切换为顶部横向导航 + 单列卡片），无横向溢出；
- 所有按钮带即时按压反馈与防连击禁用；接口出错只显示通俗中文（不暴露堆栈）。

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
- **防限流**：发送器抛出 `FLOOD_WAIT(n)`（模拟 Telegram 429）时自动把任务
  推迟到 `now + n` 秒；连续限流超 10 次转 failed。
- **外部下载器桥接**：`下载 <url>` 按模板生成命令（沙盒 dry-run）；下载产物
  可用 `本地入队 <目录>` 批量扫描媒体文件入队。
- **测试样例包**：`samples/export_package/`（13 条消息、9 个媒体文件、3 个
  故意缺失）由 `samples/make_sample_export.py` 生成，可自定义后用
  `SAMPLE_EXPORT_DIR` 环境变量指向自己的导出包。

Web 控制台「📦 导出包预览」「🚚 转发队列」两个面板可视化以上全流程，支持
注入模拟失败率/限流率演示退避与重试。

---

## 7. 接入真实通道的步骤

### 6.1 Telegram（Bot API）
1. @BotFather 创建 Bot，取得 `TELEGRAM_BOT_TOKEN` 写入 `.env`；
2. `TELEGRAM_MODE=botapi`；
3. 实现 `bots/telegram/telegram_channel.py`：用 `requests`/`httpx` 长轮询
   `getUpdates`，把更新包成 `core.bus.Incoming`，把 `Outbound` 通过
   `sendMessage`/`sendPhoto`/`sendDocument` 发送；`tg_restricted_relay` 的
   `queue.sender` 换成真实 API 调用（收到 429 时抛
   `core.queue.FloodWait(retry_after)` 即可复用全部退避逻辑）；
4. 受限频道内容需用户侧导出包（Telegram Desktop）或 MTProto 客户端库
   （如 Telethon）拉取，本套件的解析/筛选/队列层与传输层完全解耦。

### 6.2 飞书（开放平台）
1. [开放平台](https://open.feishu.cn) 创建企业自建应用，取得
   `FEISHU_APP_ID/FEISHU_APP_SECRET`，开通 **多维表格** 与 **消息与群组**
   权限，配置事件订阅（接收 `im.message.receive_v1` 与
   `card.action.trigger` 回调）；
2. `FEISHU_MODE=openapi`，写入 `FEISHU_BITABLE_APP_TOKEN` 与两张表的
   `table_id`；
3. 实现 `bots/feishu/openapi_bitable.py`：用同名方法替换本地
   `BitableEngine`（list_records/add_record/update_record/delete_record），
   调 `bitable.v1.app_table_record` 系列 API；卡片用 `im/v1/messages`
   发送 `cards.py` 生成的 JSON；回调路由到 `bot.handle_callback(value)`，
   卡片 `value` 结构已按开放平台约定设计；
4. 建表字段严格按第 4 节清单创建（字段名一致即可）。

### 6.3 微信
- **企业微信（推荐，合规）**：`WECHAT_MODE=wework`，配置
  `WEWORK_CORP_ID/AGENT_ID/SECRET`，回调模式接收消息 → `Incoming`，
  回复走应用消息 API；指令层无需任何改动。
- **wechaty 生态**：`WECHAT_MODE=wechaty` + `WECHATY_TOKEN`，经
  Gateway（HTTP/WS）桥接；个人微信协议存在封号风险，仅供个人 experimentation。
- 全部 6 个微信机器人的指令解析与数据层在三种模式下完全一致。

### 6.4 安全清单（接入真实通道前必做）
- [ ] 更换 `ENCRYPTION_MASTER_KEY` 为强随机值（已有密文需重新加密迁移）；
- [ ] `TG_FORWARD_INTERVAL_SEC` 调至 ≥2.0；
- [ ] 为各 Bot 增加用户/群白名单校验；
- [ ] `data/` 目录纳入备份；`.env` 不入库（已含在建议的 .gitignore）。

---

## 8. 测试与验收

```
python run_all_tests.py            # 107/107 通过
```

覆盖：核心库（FTS 中文检索/加密防篡改/队列状态机）、导出包解析与缺失检测、
5 个 Telegram 机器人集成、Bitable 字段校验与预警边界（-1/0/7/8/30/31 天）、
续费卡片回调、加密脱敏与「审计日志零明文」专项、6 个微信机器人、Web API
HTTP 集成测试（含全链路：入队→失败退避→重试→断点恢复→暂停恢复）。

浏览器验收记录见 `PROGRESS.md` 第 6 节。

## 9. 常见问题

- **中文搜索无结果？** 本项目对 CJK 做了双字切分索引，≥2 字走 FTS5 短语精
  确匹配，单字自动 LIKE 兜底，无需额外配置。
- **加密方案是什么？** 标准库实现的 PBKDF2-HMAC-SHA256 密钥派生 +
  HMAC-CTR 流加密 + Encrypt-then-MAC（`ENC:v1:` 前缀）。接口与 AES-GCM
  一致，生产可直接替换为 `cryptography` 库实现。
- **端口被占用？** `python start.py --port 9000`。
- **重置演示数据？** `python start.py --fresh`。
