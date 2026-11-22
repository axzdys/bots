/* 统一机器人套件 · 联调控制台前端（零依赖 vanilla JS，现代浅色风格） */
"use strict";

// ---------------------------------------------------------------- 工具
const $ = (sel, el) => (el || document).querySelector(sel);
const MAIN = () => $("#main");
let STATE = { bots: [], current: null, queueTimer: null, queueToken: 0, _cfgRaw: "" };

const PLATFORM_META = {
  wechat: { label: "微信机器人", icon: "💬", cfgGroup: "g-wechat" },
  telegram: { label: "Telegram 机器人", icon: "✈️", cfgGroup: "g-telegram" },
  feishu: { label: "飞书机器人", icon: "🐦", cfgGroup: "g-feishu" },
};

const STATUS_TAG = {
  "正常": "tag-green", "已续费待确认": "tag-yellow", "30天内临期": "tag-orange",
  "7天内紧急": "tag-red", "已过期": "tag-red",
  "待补全2FA": "tag-yellow", "建议改密": "tag-orange", "已停用": "tag-grey",
};

async function api(method, path, body) {
  const opt = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) opt.body = JSON.stringify(body);
  let resp;
  try {
    resp = await fetch(path, opt);
  } catch (e) {
    toast("网络连接失败，请确认控制台正在运行", true);
    const err = new Error("network");
    err.handled = true;
    throw err;
  }
  let data = {};
  try {
    data = await resp.json();
  } catch (e) { /* 空响应 */ }
  if (!resp.ok) {
    let msg = (data && data.error) || "服务返回了异常状态（" + resp.status + "），请稍后再试";
    // 通俗化：去掉异常类名前缀
    const m = String(msg).match(/^\w+(?:Error|Exception):\s*(.*)$/);
    if (m && m.group(1)) msg = m.group(1);
    toast(msg, true);
    const err = new Error(msg);
    err.handled = true;
    err.apiData = data;
    throw err;
  }
  return data;
}

function esc(s) {
  return String(s === null || s === undefined ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function toast(msg, kind) {
  const holder = $("#toast-holder");
  const el = document.createElement("div");
  const cls = kind === true ? "err" : (kind === "ok" ? "ok" : "");
  el.className = "toast " + cls;
  el.textContent = msg;
  holder.appendChild(el);
  requestAnimationFrame(() => el.classList.add("show"));
  setTimeout(() => {
    el.classList.remove("show");
    setTimeout(() => el.remove(), 300);
  }, (kind === true ? 4200 : 2600));
}

function modal(html) {
  const holder = $("#modal-holder");
  const mask = document.createElement("div");
  mask.className = "modal-mask";
  mask.innerHTML = '<div class="modal">' + html + "</div>";
  mask.addEventListener("click", (ev) => {
    if (ev.target === mask) mask.remove();
  });
  holder.appendChild(mask);
  return mask;
}

function h(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstChild;
}

function inlineMd(md) {
  return esc(md).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function stopQueueTimer() {
  if (STATE.queueTimer) { clearInterval(STATE.queueTimer); STATE.queueTimer = null; }
  STATE.queueToken++;
}

function setActiveSide(sel) {
  document.querySelectorAll(".side-item").forEach((el) => {
    const key = el.getAttribute("data-bot") || el.getAttribute("data-view");
    el.classList.toggle("active", key === sel);
  });
}

// 统计快照（用于“本次操作引起的变化”拆解）
async function snapshotStats(botId) {
  try {
    const s = await api("GET", "/api/overview/stats");
    return {
      botRecords: (s.bots.find((b) => b.bot_id === botId) || {}).records || 0,
      queue: s.queue,
      tables: s.tables,
      audit: s.audit_total,
    };
  } catch (e) {
    return null;
  }
}

function diffEffects(before, after) {
  if (!before || !after) return [];
  const fx = [];
  const bd = after.botRecords - before.botRecords;
  if (bd) fx.push(`本机器人数据 <b>${bd > 0 ? "+" : ""}${bd}</b> 条`);
  for (const k of ["pending", "done", "failed", "skipped"]) {
    const d = (after.queue[k] || 0) - (before.queue[k] || 0);
    if (d) {
      const name = { pending: "待发送", done: "发送完成", failed: "失败任务", skipped: "跳过" }[k];
      fx.push(`转发队列「${name}」<b>${d > 0 ? "+" : ""}${d}</b> 条`);
    }
  }
  for (const [t, v] of Object.entries(after.tables || {})) {
    const d = v - (before.tables[t] || 0);
    if (d) fx.push(`多维表格《${t}》<b>${d > 0 ? "+" : ""}${d}</b> 条记录`);
  }
  const ad = after.audit - before.audit;
  if (ad > 0) fx.push(`审计事件 <b>+${ad}</b> 条`);
  return fx;
}

// ---------------------------------------------------------------- 卡片渲染
function renderCard(card, botId) {
  const head = (card && card.header) || {};
  const tpl = head.template || "blue";
  const title = head.title && head.title.content ? head.title.content : "卡片";
  const wrap = h(
    '<div class="msg-row"><div class="msg-avatar">🐦</div>' +
    '<div class="msg-bubble card-bubble"><div class="card-head tpl-' + esc(tpl) + '">' +
    esc(title) + '</div><div class="card-body"></div><div class="card-actions"></div>' +
    '<div class="card-note"></div></div></div>'
  );
  const bodyEl = $(".card-body", wrap);
  const actionsEl = $(".card-actions", wrap);
  const noteEl = $(".card-note", wrap);
  (card.elements || []).forEach((e) => {
    if (e.tag === "markdown") {
      bodyEl.appendChild(h('<div class="md">' + inlineMd(e.content || "") + "</div>"));
    } else if (e.tag === "action") {
      (e.actions || []).forEach((btn) => {
        const b = h('<button class="btn btn-primary btn-sm">' + esc(btn.text && btn.text.content || "按钮") + "</button>");
        b.addEventListener("click", async () => {
          b.disabled = true;
          try {
            const res = await api("POST", "/api/card/callback", { bot_id: botId, value: btn.value });
            appendReplies(res.replies || []);
            toast("卡片回调已执行", "ok");
            if (STATE.current && STATE.current.type === "table") refreshCurrent();
          } catch (err) { /* 已 toast */ }
          b.disabled = false;
        });
        actionsEl.appendChild(b);
      });
    } else if (e.tag === "note") {
      noteEl.textContent = (e.elements || []).map((n) => n.content || "").join(" ｜ ");
    }
  });
  if (!actionsEl.children.length) actionsEl.remove();
  if (!noteEl.textContent) noteEl.remove();
  return wrap;
}

function appendReplies(replies) {
  const body = $(".chat-body");
  if (!body) {
    replies.forEach((r) => {
      if (r.kind === "card" && r.card) toast("📇 " + (r.card.header && r.card.header.title && r.card.header.title.content || "卡片"));
      else if (r.text) toast(r.text.slice(0, 80));
    });
    return;
  }
  replies.forEach((r) => {
    const botId = (STATE.current && STATE.current.bot_id) || "";
    if (r.kind === "card" && r.card) {
      body.appendChild(renderCard(r.card, botId));
    } else {
      const row = h('<div class="msg-row"><div class="msg-avatar">🤖</div><div><div class="msg-bubble"></div></div></div>');
      $(".msg-bubble", row).textContent = r.text || "（空回复）";
      body.appendChild(row);
    }
  });
  body.scrollTop = body.scrollHeight;
}

// ---------------------------------------------------------------- 侧边栏
const VIEW_ENTRIES = [
  { id: "overview", icon: "🏠", name: "总览" },
  { id: "export", icon: "📦", name: "导出包预览" },
  { id: "queue", icon: "🚚", name: "转发队列" },
  { id: "table:域名资产表", icon: "🌐", name: "域名资产表" },
  { id: "table:账号资产表", icon: "🔐", name: "账号资产表" },
  { id: "audit", icon: "📜", name: "审计日志" },
  { id: "config", icon: "⚙️", name: "设置" },
];

function renderSidebar() {
  const side = $("#sidebar");
  side.innerHTML = "";
  // 控制台组：总览 + 功能面板
  const g0 = h('<div class="side-group"><div class="side-label">控制台</div></div>');
  VIEW_ENTRIES.forEach((v) => attachViewItem(g0, v));
  side.appendChild(g0);
  // 机器人组
  const gBots = h('<div class="side-group"><div class="side-label">机器人</div></div>');
  const groups = { wechat: [], telegram: [], feishu: [] };
  STATE.bots.forEach((b) => (groups[b.platform] || groups.wechat).push(b));
  Object.keys(groups).forEach((pf) => {
    const meta = PLATFORM_META[pf];
    groups[pf].forEach((b) => {
      const item = h('<button class="side-item" data-bot="' + esc(b.bot_id) + '">' +
        '<span class="ico">' + meta.icon + "</span><span>" + esc(b.name) + "</span></button>");
      item.addEventListener("click", () => showBot(b));
      gBots.appendChild(item);
    });
  });
  side.appendChild(gBots);
}

function attachViewItem(groupEl, v) {
  const item = h('<button class="side-item" data-view="' + esc(v.id) + '"><span class="ico">' + v.icon + "</span><span>" + esc(v.name) + "</span></button>");
  item.addEventListener("click", () => {
    if (v.id === "overview") showOverview();
    else if (v.id === "export") showExport();
    else if (v.id === "queue") showQueue();
    else if (v.id === "audit") showAudit();
    else if (v.id === "config") showConfig();
    else showTable(v.id.slice(6));
  });
  groupEl.appendChild(item);
}

// ---------------------------------------------------------------- 总览
async function showOverview() {
  stopQueueTimer();
  STATE.current = { type: "overview" };
  setActiveSide("overview");
  MAIN().innerHTML =
    '<div class="page-title">机器人总览</div>' +
    '<div class="page-sub">三大平台 14 个机器人共享同一套数据底座，点击卡片即可体验</div>' +
    '<div id="ov-banner"></div><div id="ov-stats"></div><div id="ov-groups"></div>';
  await refreshOverview();
}

async function refreshOverview() {
  let s;
  try {
    s = await api("GET", "/api/overview/stats");
  } catch (e) { return; }
  if (!STATE.current || STATE.current.type !== "overview") return;

  const banner = $("#ov-banner");
  banner.innerHTML = "";
  banner.appendChild(h('<div class="mode-banner ' + (s.mode.level === "ok" ? "ok" : "warn") + '">' +
    (s.mode.level === "ok" ? "✅ " : "⚠️ ") + esc(s.mode.text) + "</div>"));

  const grid = $("#ov-stats");
  grid.innerHTML = "";
  const q = s.queue || {};
  [
    { lbl: "机器人", num: (s.bots || []).length, cls: "st-blue" },
    { lbl: "资源库收录", num: s.resources || 0, cls: "st-blue" },
    { lbl: "队列待发送", num: q.pending || 0, cls: (q.pending || 0) ? "st-orange" : "" },
    { lbl: "队列已完成", num: q.done || 0, cls: "st-green" },
    { lbl: "域名资产", num: (s.tables || {})["域名资产表"] || 0, cls: "st-blue" },
    { lbl: "账号资产", num: (s.tables || {})["账号资产表"] || 0, cls: "st-blue" },
    { lbl: "审计事件", num: s.audit_total || 0, cls: "" },
  ].forEach((c) => grid.appendChild(h('<div class="stat-cell ' + c.cls + '"><div class="num">' + c.num + '</div><div class="lbl">' + c.lbl + "</div></div>")));

  const holder = $("#ov-groups");
  holder.innerHTML = "";
  const groups = { wechat: [], telegram: [], feishu: [] };
  (s.bots || []).forEach((b) => (groups[b.platform] || groups.wechat).push(b));
  Object.keys(groups).forEach((pf) => {
    const meta = PLATFORM_META[pf];
    const mode = (s.mode.modes || {})[pf] || "simulate";
    const connected = mode !== "simulate" && (s.mode.tokens || {})[pf];
    const pendingCfg = mode !== "simulate" && !(s.mode.tokens || {})[pf];
    holder.appendChild(h('<div class="overview-group-title">' + meta.label + "（" +
      (mode === "simulate" ? "本地模拟" : connected ? "已接入真实通道" : "待配置真实通道") + "）</div>"));
    const gridEl = h('<div class="bot-grid"></div>');
    groups[pf].forEach((b) => {
      const statusTag = mode === "simulate"
        ? '<span class="tag tag-green">● 模拟运行中</span>'
        : connected ? '<span class="tag tag-green">● 已连接</span>'
                    : '<span class="tag tag-amber">● 待配置</span>';
      const card = h(
        '<div class="bot-card">' +
        '<div class="bc-head"><span class="bc-icon">' + meta.icon + '</span>' +
        '<div><div class="bc-name">' + esc(b.name) + '</div>' +
        '<div class="bc-meta"><span class="tag tag-grey">' + esc(b.bot_id) + "</span>" + statusTag + "</div></div></div>" +
        '<div class="bc-desc">' + esc(b.description || "") + "</div>" +
        '<div class="bc-foot"><button class="btn btn-primary btn-sm">🚀 立即体验</button>' +
        '<button class="btn btn-sm">⚙️ 配置</button></div>' +
        "</div>"
      );
      $(".bc-foot .btn-primary", card).addEventListener("click", () => {
        const bot = STATE.bots.find((x) => x.bot_id === b.bot_id);
        if (bot) showBot(bot);
      });
      $(".bc-foot .btn:not(.btn-primary)", card).addEventListener("click", () => {
        showConfig(PLATFORM_META[pf].cfgGroup);
      });
      gridEl.appendChild(card);
    });
    holder.appendChild(gridEl);
  });
}

// ---------------------------------------------------------------- 机器人对话
const QUICK_COMMANDS = {
  "tg-restricted-relay": ["帮助", "预览", "入队", "/status", "处理 20", "断点恢复"],
  "tg-omni-collector": ["帮助", "/list", "/stats"],
  "tg-deep-search": ["帮助", "/tags"],
  "tg-rss-monitor": ["帮助", "订阅列表", "抓取"],
  "tg-infra-watch": ["帮助", "/status"],
  "feishu-domain-guard": ["帮助", "巡检", "域名列表"],
  "feishu-vault-sync": ["帮助", "账号列表"],
  "feishu-bitable-reporter": ["帮助", "巡检周报", "表格统计"],
  "wx-work-copilot": ["帮助", "待办列表", "简报 早", "简报 晚"],
  "wx-social-crm": ["帮助", "好友列表", "提醒"],
  "wx-group-radar": ["帮助", "摘要历史"],
  "wx-quick-ledger": ["帮助", "账单", "报表", "往来"],
  "wx-file-secretary": ["帮助", "文件列表", "归档规则"],
  "wx-life-cron": ["帮助", "清单"],
};

// 一键示例：覆盖指令与自然语言场景，点击即发送
const EXAMPLE_MESSAGES = {
  "wx-work-copilot": [
    { label: "📋 粘贴工作群聊（自动提待办）", text: "产品经理: 新版注册页 P0 紧急，明天必须上线\n小王: 收到\n产品经理: 另外 12月25日 前要完成年度复盘报告\n运营: 周五前回复用户反馈汇总" },
    { label: "✅ 查看待办", text: "待办列表" },
    { label: "🌅 生成早间简报", text: "简报 早" },
  ],
  "wx-social-crm": [
    { label: "👥 添加好友档案", text: "好友添加 张三 生日12-01 喜好=咖啡,摄影 备注=大学室友" },
    { label: "📚 登记借出", text: "借出 张三 《深入理解计算机系统》 期限30天" },
    { label: "🔔 查看临期提醒", text: "提醒" },
  ],
  "wx-group-radar": [
    { label: "📡 粘贴群聊生成摘要", text: "张三: 域名续费方案定了，统一走阿里云，明天提交工单\n李四: 收到\n张三: 监控面板已更新 https://grafana.example.com/d/abc\n王五: 哈哈哈\n李四: 服务器磁盘快满了，本周五前清理日志\n赵六: SSL证书什么时候更新？谁负责？" },
    { label: "🗂 摘要历史", text: "摘要历史" },
  ],
  "wx-quick-ledger": [
    { label: "🍽 记一笔午餐", text: "记一笔 午餐 28元 加班餐" },
    { label: "🧮 AA 分账", text: "AA 团建聚餐 400 4人" },
    { label: "📖 本月账单", text: "账单" },
    { label: "📊 月度报表", text: "报表" },
  ],
  "wx-file-secretary": [
    { label: "🗂 归档预览", text: "归档 D:/docs/年度报告 v2 final.docx 项目=年度总结" },
    { label: "🔍 检索文件", text: "检索 年度报告" },
  ],
  "wx-life-cron": [
    { label: "⏰ 创建每日打卡提醒", text: "提醒 每天 22:00 健身打卡" },
    { label: "✅ 打卡", text: "打卡 健身打卡" },
    { label: "📋 提醒清单", text: "清单" },
  ],
  "tg-restricted-relay": [
    { label: "📦 预览导出包", text: "预览" },
    { label: "🖼 只入队图片", text: "入队 type=photo" },
    { label: "📊 队列状态", text: "/status" },
    { label: "▶️ 处理一批", text: "处理 10" },
  ],
  "tg-omni-collector": [
    { label: "🔗 收藏一个链接", text: "收藏 https://github.com/example/domain-monitor 好用的域名监控脚本" },
    { label: "📝 记一篇笔记", text: "FTS5 中文检索实践\n采用双字切分 + 短语匹配方案，LIKE 兜底单字查询" },
    { label: "🕘 最近收藏", text: "/list" },
  ],
  "tg-deep-search": [
    { label: "🔎 搜索“域名”", text: "/s 域名" },
    { label: "🏷 高频标签", text: "/tags" },
  ],
  "tg-rss-monitor": [
    { label: "📡 订阅演示源", text: "订阅 https://example.com/ops-feed.xml 发布,告警" },
    { label: "⚡ 立即抓取", text: "抓取" },
    { label: "📰 订阅列表", text: "订阅列表" },
  ],
  "tg-infra-watch": [
    { label: "💓 上报心跳", text: "心跳 web-prod-01" },
    { label: "🚨 模拟告警", text: "告警 web-prod-01 CPU 使用率 95% critical" },
    { label: "🛰 主机状态", text: "/status" },
  ],
  "feishu-domain-guard": [
    { label: "🌐 录入域名", text: "录入域名 域名=demo-site.com 注册商=阿里云 到期日期=2027-06-01 续费价格=72 自动续费=开启 用途与备注=演示站点" },
    { label: "🧭 立即巡检", text: "巡检" },
    { label: "📋 域名列表", text: "域名列表" },
  ],
  "feishu-vault-sync": [
    { label: "🔐 录入账号（密码自动加密）", text: "录入账号 平台=TestApp 账号=demo_user 邮箱=demo@example.com 分类=开发运维 2FA=未开启 密码=Demo!Pass123" },
    { label: "🔎 查账号（脱敏展示）", text: "查账号 TestApp" },
    { label: "🗂 账号列表", text: "账号列表" },
  ],
  "feishu-bitable-reporter": [
    { label: "📊 生成巡检周报卡片", text: "巡检周报" },
    { label: "📈 表格统计", text: "表格统计" },
  ],
};

function showBot(bot) {
  stopQueueTimer();
  STATE.current = { type: "bot", bot_id: bot.bot_id };
  setActiveSide(bot.bot_id);
  const meta = PLATFORM_META[bot.platform] || {};
  MAIN().innerHTML = "";
  const panel = h(
    '<div class="panel chat-panel">' +
    '<div class="chat-head"><div class="bot-avatar">' + (meta.icon || "🤖") + "</div>" +
    "<div><div class='bot-name'>" + esc(bot.name) + " <span class='tag tag-blue'>" + esc(bot.bot_id) + "</span></div>" +
    "<div class='bot-desc'>" + esc(bot.description || "") + "</div></div>" +
    '<span class="spacer" style="flex:1"></span>' +
    '<button class="btn btn-ghost btn-sm" id="chat-clear">🧹 清空对话</button></div>' +
    '<div class="chat-body"></div>' +
    '<div id="chat-chips"></div>' +
    '<div class="chat-input-row"><textarea id="chat-input" placeholder="输入指令或内容，Enter 发送（Shift+Enter 换行）"></textarea>' +
    '<button class="btn btn-primary" id="chat-send">发送</button></div></div>'
  );
  MAIN().appendChild(panel);
  const chips = $("#chat-chips", panel);
  const examples = EXAMPLE_MESSAGES[bot.bot_id] || [];
  if (examples.length) {
    chips.appendChild(h('<div class="chips-label">⚡ 一键试一试（点击即发送，无需自己想测试词）</div>'));
    const row = h('<div class="chips"></div>');
    examples.forEach((ex) => {
      const chip = h('<button class="chip example">' + esc(ex.label) + "</button>");
      chip.addEventListener("click", () => sendChat(bot, ex.text));
      row.appendChild(chip);
    });
    chips.appendChild(row);
  }
  chips.appendChild(h('<div class="chips-label">⌨️ 常用指令（点击即发送）</div>'));
  const row2 = h('<div class="chips"></div>');
  (QUICK_COMMANDS[bot.bot_id] || []).forEach((c) => {
    const chip = h('<button class="chip">' + esc(c) + "</button>");
    chip.addEventListener("click", () => sendChat(bot, c));
    row2.appendChild(chip);
  });
  chips.appendChild(row2);

  $("#chat-clear", panel).addEventListener("click", () => {
    $(".chat-body", panel).innerHTML = "";
    toast("对话已清空（数据记录保留）");
  });
  const input = $("#chat-input", panel);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      const text = input.value.trim();
      if (text) sendChat(bot, text);
    }
  });
  $("#chat-send", panel).addEventListener("click", () => {
    const text = input.value.trim();
    if (text) sendChat(bot, text);
  });
  const hi = h('<div class="msg-row"><div class="msg-avatar">🤖</div><div><div class="msg-bubble"></div></div></div>');
  $(".msg-bubble", hi).textContent =
    "你好，我是「" + bot.name + "」，运行在本地模拟通道。\n" +
    "点下方「⚡ 一键试一试」可以直接看效果，或输入指令。\n\n指令帮助：\n" + (bot.help_text || "");
  $(".chat-body", panel).appendChild(hi);
}

async function sendChat(bot, text) {
  const input = $("#chat-input");
  const sendBtn = $("#chat-send");
  const body = $(".chat-body");
  if (!body) return;
  const before = await snapshotStats(bot.bot_id);

  const row = h('<div class="msg-row me"><div class="msg-avatar">🙋</div><div><div class="msg-bubble"></div><div class="msg-meta"></div></div></div>');
  $(".msg-bubble", row).textContent = text;
  $(".msg-meta", row).textContent = "测试用户 · " + new Date().toLocaleTimeString("zh-CN");
  body.appendChild(row);
  body.scrollTop = body.scrollHeight;
  if (input) input.value = "";
  // 防连击
  if (sendBtn) sendBtn.disabled = true;
  try {
    const res = await api("POST", "/api/message", { bot_id: bot.bot_id, text });
    appendReplies(res.replies || []);
  } catch (err) {
    if (!err.handled) toast("发送失败，请稍后再试", true);
  }
  if (sendBtn) sendBtn.disabled = false;
  // 拆解展示：输入 → 识别结果（上方回复）→ 数据变化
  const after = await snapshotStats(bot.bot_id);
  const fx = diffEffects(before, after);
  if (fx.length) {
    const box = h('<div class="effects-box"><div class="fx-title">🧩 本次操作引起的数据变化</div>' + fx.join(" ｜ ") + "</div>");
    body.appendChild(box);
    body.scrollTop = body.scrollHeight;
  }
}

// ---------------------------------------------------------------- 导出包预览
function showExport() {
  stopQueueTimer();
  STATE.current = { type: "export" };
  setActiveSide("export");
  MAIN().innerHTML =
    '<div class="page-title">导出包解析与筛选</div>' +
    '<div class="page-sub">解析 Telegram 导出包（result.json），筛选后一键入队转发；缺失文件自动标出并在发送时跳过</div>' +
    '<div class="panel"><div class="panel-title">筛选条件 <span class="spacer"></span>' +
    '<button class="btn" id="exp-preview">🔍 预览统计</button>' +
    '<button class="btn btn-primary" id="exp-enqueue">📥 按筛选入队</button></div>' +
    '<div class="filter-row">' +
    '<label>媒体类型</label><input id="f-type" placeholder="photo,video 或 图片,视频" style="width:150px">' +
    '<label>ID 范围</label><input id="f-id" placeholder="100-200" style="width:100px">' +
    '<label>起</label><input id="f-from" placeholder="2025-09-01" style="width:120px">' +
    '<label>止</label><input id="f-to" placeholder="2025-10-31" style="width:120px">' +
    '<label>关键词</label><input id="f-kw" placeholder="教程" style="width:110px">' +
    "</div></div>" +
    '<div class="panel"><div class="panel-title">解析统计</div><div id="exp-stats"></div></div>' +
    '<div class="panel"><div class="panel-title">消息明细</div><div id="exp-msgs"></div></div>';
  $("#exp-preview").addEventListener("click", () => loadExport(false));
  $("#exp-enqueue").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const res = await api("POST", "/api/queue/enqueue", { expr: buildExpr() });
      toast("已入队 " + res.enqueued + " 条转发任务，去「转发队列」处理", "ok");
      loadExport(true);
    } catch (e) { /* toast */ }
    btn.disabled = false;
  });
  loadExport(false);
}

function buildExpr() {
  const parts = [];
  const t = $("#f-type") ? $("#f-type").value.trim() : "";
  if (t) parts.push("type=" + t);
  const idr = $("#f-id") ? $("#f-id").value.trim() : "";
  if (idr) parts.push("id=" + idr);
  const from = $("#f-from") ? $("#f-from").value.trim() : "";
  if (from) parts.push("from=" + from);
  const to = $("#f-to") ? $("#f-to").value.trim() : "";
  if (to) parts.push("to=" + to);
  const kw = $("#f-kw") ? $("#f-kw").value.trim() : "";
  if (kw) parts.push("kw=" + kw);
  return parts.join(" ");
}

async function loadExport(enqueueMode) {
  try {
    const stats = await api("GET", "/api/export/preview?expr=" + encodeURIComponent(buildExpr()));
    const st = $("#exp-stats");
    st.innerHTML = "";
    const grid = h('<div class="stat-grid"></div>');
    const cells = [
      { lbl: "解析消息", num: stats.parsed, cls: "st-blue" },
      { lbl: "筛选命中", num: stats.selected, cls: "st-blue" },
      { lbl: "缺失媒体", num: stats.missing_count, cls: stats.missing_count ? "st-red" : "st-green" },
    ];
    Object.entries(stats.by_type || {}).forEach(([k, v]) => cells.push({ lbl: "类型 " + k, num: v, cls: "" }));
    cells.forEach((c) => grid.appendChild(h('<div class="stat-cell ' + c.cls + '"><div class="num">' + c.num + '</div><div class="lbl">' + esc(c.lbl) + "</div></div>")));
    st.appendChild(grid);
    const selSet = new Set(stats.selected_ids || []);
    if (stats.missing_files && stats.missing_files.length) {
      st.appendChild(h('<div class="missing">⚠️ 缺失文件（' + stats.missing_files.length + " 个，发送时将自动跳过）：" +
        stats.missing_files.map((f) => esc(f)).join("、 ") + "</div>"));
    } else {
      st.appendChild(h('<div class="ok-txt">✅ 无缺失媒体文件</div>'));
    }
    const holder = $("#exp-msgs");
    holder.innerHTML = "";
    if (!(stats.messages || []).length) {
      holder.appendChild(h('<div class="empty-tip">导出包为空。</div>'));
      return;
    }
    const tbl = h('<table class="data"><thead><tr><th>#</th><th>日期</th><th>类型</th><th>内容</th><th>媒体文件</th><th>选中</th></tr></thead><tbody></tbody></table>');
    const tbody = $("tbody", tbl);
    (stats.messages || []).forEach((m) => {
      const sel = selSet.has(m.msg_id);
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + m.msg_id + "</td>" +
        "<td>" + esc(m.date) + "</td>" +
        '<td><span class="tag ' + (m.media_type === "text" ? "tag-grey" : "tag-blue") + '">' + esc(m.media_type) + "</span></td>" +
        "<td>" + esc((m.text || "").slice(0, 60)) + "</td>" +
        "<td>" + (m.media_path ? esc(m.media_path) + (m.media_exists ? ' <span class="ok-txt">✓</span>' : ' <span class="missing">✗ 缺失</span>') : "-") + "</td>" +
        "<td>" + (sel ? "✅" : "—") + "</td>";
      tbody.appendChild(tr);
    });
    holder.appendChild(tbl);
    if (enqueueMode) toast("入队完成，可在「转发队列」查看", "ok");
  } catch (e) { /* toast 已提示 */ }
}

// ---------------------------------------------------------------- 转发队列
function showQueue() {
  STATE.current = { type: "queue" };
  setActiveSide("queue");
  MAIN().innerHTML =
    '<div class="page-title">转发队列</div>' +
    '<div class="page-sub">断点续传状态机：待发送 → 发送完成 / 退避重试 / 失败 / 跳过（媒体缺失）。可注入模拟失败与限流演示退避</div>' +
    '<div class="panel"><div class="panel-title">队列控制 <span class="spacer"></span>' +
    '<button class="btn btn-primary" id="q-run">▶ 处理一批(10)</button>' +
    '<button class="btn" id="q-pause">⏸ 暂停</button><button class="btn" id="q-resume">▶️ 恢复</button>' +
    '<button class="btn" id="q-retry">♻ 重试失败</button><button class="btn" id="q-recover">🧩 断点恢复</button>' +
    '<button class="btn btn-danger" id="q-clear">🗑 清空</button></div>' +
    '<div class="filter-row"><label>发送间隔(秒/条)</label><input id="q-interval" value="0.3" style="width:80px">' +
    '<label>模拟失败率%</label><input id="q-fail" value="0" style="width:70px">' +
    '<label>模拟限流率%</label><input id="q-flood" value="0" style="width:70px">' +
    '<button class="btn btn-sm" id="q-apply">应用</button>' +
    '<span style="flex:1"></span>' +
    '<label>本地目录入队</label><input id="q-dir" placeholder="./downloads" style="width:150px">' +
    '<button class="btn btn-sm" id="q-local">入队</button>' +
    '<span id="q-paused" class="tag tag-grey" style="display:none">⏸ 已暂停</span></div>' +
    '<div class="stat-grid" id="q-stats"></div></div>' +
    '<div class="panel"><div class="panel-title">任务明细</div><div id="q-jobs"></div></div>';
  $("#q-run").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    try {
      const res = await api("POST", "/api/queue/run", { n: 10 });
      const s = res.summary || {};
      toast("处理 " + (s.processed || 0) + " 条：完成 " + (s.sent || 0) + "｜退避重试 " + (s.retried || 0) + "（限流 " + (s.flood_waits || 0) + "）｜失败 " + (s.failed || 0) + "｜跳过 " + (s.skipped || 0));
      refreshQueue();
    } catch (e) { /* toast */ }
    btn.disabled = false;
  });
  $("#q-pause").addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    await api("POST", "/api/queue/pause", {});
    toast("队列已暂停（断点已保存）", "ok");
    refreshQueue();
    ev.currentTarget.disabled = false;
  });
  $("#q-resume").addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    await api("POST", "/api/queue/resume", {});
    toast("队列已恢复", "ok");
    refreshQueue();
    ev.currentTarget.disabled = false;
  });
  $("#q-retry").addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    const r = await api("POST", "/api/queue/retry_failed", {});
    toast("已把 " + r.recovered + " 条失败任务重新入队", "ok");
    refreshQueue();
    ev.currentTarget.disabled = false;
  });
  $("#q-recover").addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    const r = await api("POST", "/api/queue/recover", {});
    toast("断点恢复：" + r.recovered + " 条中断任务已复位", "ok");
    refreshQueue();
    ev.currentTarget.disabled = false;
  });
  $("#q-clear").addEventListener("click", async (ev) => {
    ev.currentTarget.disabled = true;
    const r = await api("POST", "/api/queue/clear", {});
    toast("已清空 " + r.cleared + " 条队列任务");
    refreshQueue();
    ev.currentTarget.disabled = false;
  });
  $("#q-apply").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    btn.disabled = true;
    const interval = parseFloat($("#q-interval").value || "0");
    const fail = parseInt($("#q-fail").value || "0", 10);
    const flood = parseInt($("#q-flood").value || "0", 10);
    await api("POST", "/api/queue/set_interval", { interval });
    await api("POST", "/api/queue/set_sim", { relay_sim_fail_rate: fail, relay_sim_flood_rate: flood });
    toast("已应用：间隔 " + interval + " 秒，失败率 " + fail + "%，限流率 " + flood + "%", "ok");
    btn.disabled = false;
  });
  $("#q-local").addEventListener("click", async (ev) => {
    const btn = ev.currentTarget;
    const dir = $("#q-dir").value.trim();
    if (!dir) { toast("请先输入要扫描的目录路径", true); return; }
    btn.disabled = true;
    try {
      const r = await api("POST", "/api/queue/enqueue_local", { dir });
      toast("扫描到 " + r.found + " 个媒体文件，已入队 " + r.enqueued + " 条", "ok");
      refreshQueue();
    } catch (e) { /* toast */ }
    btn.disabled = false;
  });
  refreshQueue();
  startQueueTimer();
}

function startQueueTimer() {
  stopQueueTimer();
  const token = ++STATE.queueToken;
  STATE.queueTimer = setInterval(() => {
    if (STATE.current && STATE.current.type === "queue") refreshQueue(token);
    else stopQueueTimer();
  }, 4000);
}

async function refreshQueue(token) {
  if (token !== undefined && token !== STATE.queueToken) return;
  try {
    const data = await api("GET", "/api/queue");
    if (!STATE.current || STATE.current.type !== "queue") return;
    const s = data.stats || {};
    const grid = $("#q-stats");
    if (!grid) return;
    grid.innerHTML = "";
    const cells = [
      { lbl: "待发送", num: s.pending || 0, cls: "st-blue" },
      { lbl: "发送中", num: s.processing || 0, cls: "" },
      { lbl: "完成", num: s.done || 0, cls: "st-green" },
      { lbl: "失败", num: s.failed || 0, cls: "st-red" },
      { lbl: "跳过", num: s.skipped || 0, cls: "st-orange" },
      { lbl: "合计", num: s.total || 0, cls: "st-blue" },
    ];
    cells.forEach((c) => grid.appendChild(h('<div class="stat-cell ' + c.cls + '"><div class="num">' + c.num + '</div><div class="lbl">' + c.lbl + "</div></div>")));
    const paused = $("#q-paused");
    if (paused) paused.style.display = s.paused ? "inline-block" : "none";
    const holder = $("#q-jobs");
    holder.innerHTML = "";
    if (!(data.jobs || []).length) {
      holder.appendChild(h('<div class="empty-tip">队列为空。去「导出包预览」入队，或在上方从本地目录入队。</div>'));
      return;
    }
    const STATUS_CLS = { pending: "tag-blue", processing: "tag-yellow", done: "tag-green", failed: "tag-red", skipped: "tag-grey" };
    const STATUS_TXT = { pending: "待发送", processing: "发送中", done: "完成", failed: "失败", skipped: "跳过" };
    const tbl = h('<table class="data"><thead><tr><th>#</th><th>来源消息</th><th>类型</th><th>内容</th><th>状态</th><th>重试</th><th>说明</th></tr></thead><tbody></tbody></table>');
    const tbody = $("tbody", tbl);
    (data.jobs || []).slice(0, 60).forEach((j) => {
      const tr = document.createElement("tr");
      tr.innerHTML = "<td>" + j.id + "</td><td>" + esc(j.msg_id) + "</td><td>" + esc(j.media_type || "文本") + "</td><td>" +
        esc((j.text || "").slice(0, 36) || j.media_path || "-") + '</td><td><span class="tag ' + (STATUS_CLS[j.status] || "tag-grey") + '">' +
        (STATUS_TXT[j.status] || j.status) + "</span></td><td>" + (j.attempts || 0) + "/" + (j.flood_count || 0) + "🔄</td><td>" +
        '<span style="font-size:12px;color:#64748B">' + esc(j.last_error || "") + "</span></td>";
      tbody.appendChild(tr);
    });
    holder.appendChild(tbl);
  } catch (e) { /* toast */ }
}

// ---------------------------------------------------------------- 多维表格
function showTable(name) {
  stopQueueTimer();
  STATE.current = { type: "table", table: name };
  setActiveSide("table:" + name);
  const isDomain = name === "域名资产表";
  const toolbar = isDomain
    ? '<button class="btn btn-primary" id="t-add">➕ 新增域名</button>' +
      '<button class="btn" id="t-inspect">🧭 立即巡检</button>'
    : '<button class="btn btn-primary" id="t-add">➕ 新增账号</button>' +
      '<input id="t-search" placeholder="搜索平台 / 账号 / 邮箱…" style="width:200px"><button class="btn" id="t-search-btn">🔍 搜索</button>';
  MAIN().innerHTML =
    '<div class="page-title">' + (isDomain ? "域名资产表" : "账号资产表") + "</div>" +
    '<div class="page-sub">' + (isDomain
      ? "临期预警自动流转：正常 → 30天内临期 → 7天内紧急 → 已过期；点「标记续费」会顺延到期日期"
      : "凭证加密存储（ENC:v1），页面与接口只显示脱敏内容，绝不回显明文") + "</div>" +
    '<div class="panel"><div class="panel-title"><span class="tag tag-grey" id="t-count"></span><span class="spacer"></span>' + toolbar +
    '<button class="btn" id="t-refresh">🔄 刷新</button></div>' +
    '<div id="t-body"></div></div>';
  $("#t-refresh").addEventListener("click", () => loadTable(name));
  $("#t-add").addEventListener("click", () => openRecordModal(name, null));
  if (isDomain) {
    $("#t-inspect").addEventListener("click", async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        const res = await api("POST", "/api/domain/inspect", {});
        (res.replies || []).forEach((r) => toast(r.text ? r.text.slice(0, 60) : "🧭 巡检卡片已生成"));
        loadTable(name);
      } catch (e) { /* toast */ }
      ev.currentTarget.disabled = false;
    });
  } else {
    const doSearch = () => loadTable(name, $("#t-search").value.trim());
    $("#t-search-btn").addEventListener("click", doSearch);
    $("#t-search").addEventListener("keydown", (ev) => { if (ev.key === "Enter") doSearch(); });
  }
  loadTable(name);
}

async function refreshCurrent() {
  if (STATE.current && STATE.current.type === "table") loadTable(STATE.current.table);
}

async function loadTable(name, q) {
  try {
    const data = await api("GET", "/api/table/" + encodeURIComponent(name) + "/records" + (q ? "?q=" + encodeURIComponent(q) : ""));
    if (!STATE.current || STATE.current.type !== "table" || STATE.current.table !== name) return;
    const cnt = $("#t-count");
    if (cnt) cnt.textContent = data.count + " 条记录";
    const holder = $("#t-body");
    holder.innerHTML = "";
    if (!(data.records || []).length) {
      holder.appendChild(h('<div class="empty-tip">暂无记录，点击右上角「新增」。</div>'));
      return;
    }
    const fieldKeys = (data.fields || []).map((f) => f.key);
    const tbl = h('<table class="data"><thead><tr>' + fieldKeys.map((k) => "<th>" + esc(k) + "</th>").join("") + "<th>操作</th></tr></thead><tbody></tbody></table>");
    const tbody = $("tbody", tbl);
    (data.records || []).forEach((r) => {
      const tr = document.createElement("tr");
      fieldKeys.forEach((k) => {
        const td = document.createElement("td");
        let v = r.fields[k];
        if (k === "预警状态" || k === "安全状态") {
          td.innerHTML = '<span class="tag ' + (STATUS_TAG[v] || "tag-grey") + '">' + esc(v || "-") + "</span>";
        } else if (k === "剩余天数" && v !== null && v !== undefined) {
          td.innerHTML = v < 0 ? '<span class="missing">过期 ' + (-v) + " 天</span>" : esc(v) + " 天";
        } else {
          td.textContent = (v === null || v === undefined || v === "") ? "-" : String(v);
        }
        tr.appendChild(td);
      });
      const tdOps = h('<td><div class="row-actions"></div></td>');
      const ops = $(".row-actions", tdOps);
      if (name === "域名资产表") {
        const renewBtn = h('<button class="btn btn-sm">标记续费</button>');
        renewBtn.addEventListener("click", async () => {
          renewBtn.disabled = true;
          try {
            const res = await api("POST", "/api/card/callback", { bot_id: "feishu-domain-guard", value: { action: "domain_mark_renewed", record_id: r.id } });
            (res.replies || []).forEach((rp) => toast(rp.text ? rp.text.slice(0, 70) : "已标记续费", "ok"));
            loadTable(name);
          } catch (e) { /* toast */ }
          renewBtn.disabled = false;
        });
        const confirmBtn = h('<button class="btn btn-sm">确认续费</button>');
        confirmBtn.addEventListener("click", async () => {
          confirmBtn.disabled = true;
          await api("POST", "/api/message", { bot_id: "feishu-domain-guard", text: "确认续费 " + r.id });
          toast("已确认续费 → 状态恢复正常", "ok");
          loadTable(name);
          confirmBtn.disabled = false;
        });
        ops.appendChild(renewBtn);
        ops.appendChild(confirmBtn);
      }
      const editBtn = h('<button class="btn btn-sm">编辑</button>');
      editBtn.addEventListener("click", () => openRecordModal(name, r));
      const delBtn = h('<button class="btn btn-sm btn-danger">删除</button>');
      delBtn.addEventListener("click", async () => {
        if (!confirm("确认删除记录 #" + r.id + "？删除后不可恢复。")) return;
        delBtn.disabled = true;
        await api("DELETE", "/api/table/" + encodeURIComponent(name) + "/records/" + r.id, {});
        toast("已删除 #" + r.id);
        loadTable(name);
        delBtn.disabled = false;
      });
      ops.appendChild(editBtn);
      ops.appendChild(delBtn);
      tr.appendChild(tdOps);
      tbody.appendChild(tr);
    });
    holder.appendChild(tbl);
  } catch (e) { /* toast */ }
}

function openRecordModal(name, rec) {
  const isDomain = name === "域名资产表";
  const fields = isDomain ? [
    { key: "域名", label: "域名 *", type: "text" },
    { key: "注册商", label: "注册商", type: "select", options: ["阿里云", "腾讯云", "Cloudflare", "Namecheap", "GoDaddy", "其他"] },
    { key: "DNS托管", label: "DNS托管", type: "select", options: ["阿里云DNS", "腾讯云DNSPod", "Cloudflare DNS", "自建", "其他"] },
    { key: "到期日期", label: "到期日期", type: "date" },
    { key: "自动续费", label: "自动续费", type: "select", options: ["开启", "关闭"] },
    { key: "续费价格", label: "续费价格(元/年)", type: "number" },
    { key: "用途与备注", label: "用途与备注", type: "text" },
  ] : [
    { key: "平台/服务名称", label: "平台/服务名称 *", type: "text" },
    { key: "账号/用户名", label: "账号/用户名", type: "text" },
    { key: "绑定邮箱", label: "绑定邮箱", type: "text" },
    { key: "分类标签", label: "分类标签", type: "select", options: ["开发运维", "云服务", "社交邮箱", "购物/生活", "媒体/订阅", "其他"] },
    { key: "登录地址", label: "登录地址", type: "text" },
    { key: "2FA/验证方式", label: "2FA/验证方式", type: "select", options: ["验证器App(TOTP)", "邮箱验证码", "短信验证", "硬件密钥", "未开启"] },
    { key: "加密凭证/密码提示", label: rec ? "新密码（留空=不修改）" : "密码/凭证（保存后自动加密，永不回显）", type: "password" },
    { key: "备注", label: "备注", type: "text" },
  ];
  const mask = modal(
    "<h3>" + (rec ? "编辑记录 #" + rec.id : "新增" + name + "记录") + "</h3>" +
    '<div id="m-form">' +
    fields.map((f) => {
      const val = rec && rec.fields[f.key] !== undefined && rec.fields[f.key] !== null ? String(rec.fields[f.key]) : "";
      if (f.type === "select") {
        return '<div class="form-row"><label>' + esc(f.label) + "</label><select data-fk=\"" + esc(f.key) + '">' +
          '<option value="">-</option>' + f.options.map((o) => '<option' + (val === o ? " selected" : "") + ">" + esc(o) + "</option>").join("") + "</select></div>";
      }
      if (f.type === "password") {
        return '<div class="form-row"><label>' + esc(f.label) + '</label><input type="password" data-fk="' + esc(f.key) + '" autocomplete="new-password" value=""></div>';
      }
      return '<div class="form-row"><label>' + esc(f.label) + '</label><input type="' + f.type + '" data-fk="' + esc(f.key) + '" value="' + esc(f.type === "date" ? val.slice(0, 10) : val) + '"></div>';
    }).join("") + "</div>" +
    '<div class="modal-foot"><button class="btn" id="m-cancel">取消</button><button class="btn btn-primary" id="m-save">保存</button></div>'
  );
  $("#m-cancel", mask).addEventListener("click", () => mask.remove());
  $("#m-save", mask).addEventListener("click", async () => {
    const btn = $("#m-save", mask);
    const collected = {};
    mask.querySelectorAll("[data-fk]").forEach((el) => {
      const k = el.getAttribute("data-fk");
      const v = el.value.trim();
      if (v !== "") collected[k] = v;
    });
    btn.disabled = true;
    try {
      if (rec) {
        await api("PUT", "/api/table/" + encodeURIComponent(name) + "/records/" + rec.id, { fields: collected });
        toast("已保存修改", "ok");
      } else {
        await api("POST", "/api/table/" + encodeURIComponent(name), { fields: collected });
        toast("已新增记录" + (isDomain ? "，并自动完成巡检定级" : "，凭证已加密存储"), "ok");
      }
      mask.remove();
      loadTable(name);
    } catch (e) { /* 校验错误已 toast */ }
    btn.disabled = false;
  });
}

// ---------------------------------------------------------------- 审计
async function showAudit() {
  stopQueueTimer();
  STATE.current = { type: "audit" };
  setActiveSide("audit");
  MAIN().innerHTML =
    '<div class="page-title">审计日志</div>' +
    '<div class="page-sub">谁在什么时间做了什么；含密码/凭证的消息在记录前已自动脱敏</div>' +
    '<div class="panel"><div class="panel-title">最近 120 条 <span class="spacer"></span><button class="btn" id="a-refresh">🔄 刷新</button></div><div id="a-body"></div></div>';
  $("#a-refresh").addEventListener("click", showAudit);
  await renderAudit();
}

async function renderAudit() {
  const data = await api("GET", "/api/audit");
  const holder = $("#a-body");
  if (!holder) return;
  holder.innerHTML = "";
  if (!(data.audit || []).length) {
    holder.appendChild(h('<div class="empty-tip">还没有任何记录。</div>'));
    return;
  }
  const tbl = h('<table class="data"><thead><tr><th>时间</th><th>操作者</th><th>机器人</th><th>动作</th><th>详情</th></tr></thead><tbody></tbody></table>');
  const tbody = $("tbody", tbl);
  (data.audit || []).forEach((a) => {
    const tr = document.createElement("tr");
    tr.innerHTML = "<td style='white-space:nowrap;color:#64748B;font-size:12px'>" + esc(a.ts) + "</td><td>" + esc(a.actor) + "</td><td>" + esc(a.bot) +
      '</td><td><span class="tag tag-blue">' + esc(a.action) + '</span></td><td style="font-size:12px;color:#64748B">' + esc(a.detail) + "</td>";
    tbody.appendChild(tr);
  });
  holder.appendChild(tbl);
}

// ---------------------------------------------------------------- 设置中心（分区导航 + 折叠卡片）
let CFG = { groups: [], values: {}, initial: {}, active: null, collapsedGroups: {}, mode: null, loaded: false };

async function showConfig(focusGroupId) {
  stopQueueTimer();
  STATE.current = { type: "config" };
  setActiveSide("config");
  MAIN().innerHTML =
    '<div class="page-title">设置</div>' +
    '<div class="page-sub">所有配置都是大白话表单，保存后自动写入 .env 文件；不需要懂任何代码</div>' +
    '<div class="cfg-toolbar" id="cfg-bar"><span id="cfg-mode-banner"></span><span style="flex:1"></span>' +
    '<span id="cfg-dirty" style="display:none;color:#D97706;font-size:12.5px;font-weight:600"><span class="dirty-dot"></span> <span id="cfg-dirty-n">有未保存的修改</span></span>' +
    '<button class="btn btn-primary" id="cfg-save">💾 保存配置</button></div>' +
    '<div class="settings-layout"><aside class="settings-nav" id="cfg-nav"><div class="sn-label">设置分类</div></aside>' +
    '<div class="settings-content" id="cfg-content"></div></div>';
  CFG.collapsedGroups = {};
  await loadConfigForm(focusGroupId);
  document.getElementById("cfg-save").addEventListener("click", saveConfig);
  if (focusGroupId) {
    const pane = document.querySelector(".settings-card");
    if (pane) pane.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

async function loadConfigForm(focusGroupId) {
  let data;
  try {
    data = await api("GET", "/api/config/form");
  } catch (e) { return; }
  CFG.groups = data.groups || [];
  CFG.mode = data.mode || {};
  CFG.values = {};
  CFG.initial = {};
  CFG.groups.forEach((g) => g.fields.forEach((f) => {
    const cur = (f.type === "password") ? "" : (f.current || "");
    CFG.values[f.key] = cur;
    CFG.initial[f.key] = cur;
  }));
  CFG.loaded = true;
  renderConfigNav();
  const wanted = focusGroupId ? focusGroupId.replace(/^g-/, "") : null;
  const activeId = (wanted && CFG.groups.some((g) => g.id === wanted)) ? wanted : (CFG.groups[0] ? CFG.groups[0].id : null);
  selectGroup(activeId);
  renderModeBanner();
}

function renderModeBanner() {
  const banner = document.getElementById("cfg-mode-banner");
  if (!banner || !CFG.mode) return;
  banner.innerHTML = '<span class="mode-banner ' + (CFG.mode.level === "ok" ? "ok" : "warn") + '" style="margin:0;padding:8px 14px">' +
    (CFG.mode.level === "ok" ? "✅ " : "⚠️ ") + esc(CFG.mode.text) + "</span>";
}

function renderConfigNav() {
  const nav = document.getElementById("cfg-nav");
  if (!nav) return;
  nav.innerHTML = '<div class="sn-label">设置分类</div>';
  CFG.groups.forEach((g) => {
    const item = document.createElement("button");
    item.className = "sn-item";
    item.setAttribute("data-g", g.id);
    item.innerHTML = '<span class="sn-icon">' + g.icon + '</span>' +
      '<span class="sn-text"><span class="sn-title">' + esc(g.title) + '</span>' +
      '<span class="sn-desc">' + g.fields.length + ' 项配置</span></span>' +
      '<span class="sn-dot" id="sn-dot-' + g.id + '" style="display:none"></span>';
    item.addEventListener("click", () => selectGroup(g.id));
    nav.appendChild(item);
  });
}

function selectGroup(gid) {
  CFG.active = gid;
  document.querySelectorAll(".sn-item").forEach((el) => {
    el.classList.toggle("active", el.getAttribute("data-g") === gid);
  });
  renderGroupPane();
}

function groupDirty(gid) {
  const g = CFG.groups.find((x) => x.id === gid);
  if (!g) return false;
  return g.fields.some((f) => {
    const v = CFG.values[f.key];
    const i = CFG.initial[f.key];
    // 密码型：留空视为未修改
    if (f.type === "password") return v !== "" && v !== (f.masked_current || "");
    return (v || "") !== (i || "");
  });
}

function refreshDirtyUI() {
  let dirtyCount = 0;
  CFG.groups.forEach((g) => {
    const dirty = groupDirty(g.id);
    if (dirty) dirtyCount++;
    const dot = document.getElementById("sn-dot-" + g.id);
    if (dot) dot.style.display = dirty ? "inline-block" : "none";
  });
  const bar = document.getElementById("cfg-dirty");
  if (bar) bar.style.display = dirtyCount ? "inline-flex" : "none";
  const n = document.getElementById("cfg-dirty-n");
  if (n) n.textContent = dirtyCount + " 个分区有未保存的修改";
}

function renderGroupPane() {
  const g = CFG.groups.find((x) => x.id === CFG.active);
  const content = document.getElementById("cfg-content");
  if (!g || !content) return;
  content.innerHTML = "";

  const errBox = document.createElement("div");
  errBox.id = "cfg-err-slot";

  const collapsed = !!CFG.collapsedGroups[g.id];
  const card = document.createElement("div");
  card.className = "settings-card";
  const head = document.createElement("div");
  head.className = "sc-head";
  head.innerHTML = '<span class="sc-icon">' + g.icon + '</span>' +
    '<div class="sc-titles"><div class="sc-title">' + esc(g.title) + '</div>' +
    '<div class="sc-desc">' + esc(g.desc) + '</div></div>' +
    '<button class="sc-chevron" title="折叠/展开">' + (collapsed ? "▸" : "▾") + "</button>";
  const bodyEl = document.createElement("div");
  bodyEl.className = "sc-body" + (collapsed ? " collapsed" : "");
  head.addEventListener("click", (ev) => {
    if (ev.target.closest(".sc-chevron") === null && ev.target !== head.querySelector(".sc-chevron")) {
      // 点头部任意处均可折叠
    }
    CFG.collapsedGroups[g.id] = !CFG.collapsedGroups[g.id];
    const c = CFG.collapsedGroups[g.id];
    bodyEl.classList.toggle("collapsed", c);
    head.querySelector(".sc-chevron").textContent = c ? "▸" : "▾";
  });
  const fieldsEl = document.createElement("div");
  fieldsEl.className = "cfg-fields";
  const common = g.fields.filter((f) => !f.advanced);
  const advanced = g.fields.filter((f) => f.advanced);
  common.forEach((f) => fieldsEl.appendChild(renderConfigField(f)));

  if (advanced.length) {
    const advWrap = document.createElement("div");
    advWrap.className = "adv-wrap";
    const advBtn = document.createElement("button");
    advBtn.className = "adv-toggle";
    advBtn.textContent = "▸ 高级设置（不常用参数，默认折叠）";
    const advBlock = document.createElement("div");
    advBlock.className = "adv-block";
    advanced.forEach((f) => advBlock.appendChild(renderConfigField(f)));
    advBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const open = advBlock.classList.toggle("open");
      advBtn.textContent = (open ? "▾" : "▸") + " 高级设置（不常用参数，默认折叠）";
    });
    advWrap.appendChild(advBtn);
    advWrap.appendChild(advBlock);
    fieldsEl.appendChild(advWrap);
  }

  bodyEl.appendChild(fieldsEl);
  card.appendChild(head);
  card.appendChild(bodyEl);
  content.appendChild(errBox);
  content.appendChild(card);
}

function renderConfigField(f) {
  const el = h('<div class="cfg-field"><div class="cf-label-col"></div><div class="cf-control"></div></div>');
  const labelCol = el.querySelector(".cf-label-col");
  const ctrl = el.querySelector(".cf-control");
  const restartTag = f.restart ? '<span class="restart-tag">重启生效</span>' : "";
  labelCol.appendChild(h('<div class="cf-name">' + esc(f.label) + restartTag + "</div>"));
  labelCol.appendChild(h('<div class="cf-desc">' + esc(f.desc || "") + "</div>"));
  if (f.example) labelCol.appendChild(h('<div class="cf-example">示例：' + esc(f.example) + "</div>"));

  const bind = (input) => {
    input.addEventListener("input", () => {
      CFG.values[f.key] = input.value.trim();
      refreshDirtyUI();
    });
    return input;
  };

  if (f.type === "select") {
    const sel = h('<select data-cfg="' + esc(f.key) + '"></select>');
    (f.options || []).forEach((o) => {
      const opt = h('<option value="' + esc(o.v) + '">' + esc(o.label || o.v) + "</option>");
      if ((CFG.values[f.key] || "") === o.v) opt.selected = true;
      sel.appendChild(opt);
    });
    sel.addEventListener("change", () => { CFG.values[f.key] = sel.value; refreshDirtyUI(); });
    ctrl.appendChild(sel);
  } else if (f.type === "password") {
    const wrap = h('<div class="pwd-wrap"></div>');
    const input = h('<input type="password" data-cfg="' + esc(f.key) + '" autocomplete="new-password" placeholder="' +
      (f.is_set ? "已设置（" + esc(f.masked_current || "已保存") + "），留空则不修改" : "尚未设置") + '">');
    const eye = h('<button class="pwd-eye" title="显示/隐藏">👁</button>');
    eye.addEventListener("click", () => {
      input.type = input.type === "password" ? "text" : "password";
      eye.textContent = input.type === "password" ? "👁" : "🙈";
    });
    wrap.appendChild(input);
    wrap.appendChild(eye);
    if (f.action === "random") {
      const dice = h('<button class="btn btn-sm" style="margin-top:7px">🎲 随机生成一个安全密钥</button>');
      dice.addEventListener("click", () => {
        const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
        let out = "";
        for (let i = 0; i < 36; i++) out += chars[Math.floor(Math.random() * chars.length)];
        input.type = "text";
        eye.textContent = "🙈";
        input.value = out;
        CFG.values[f.key] = out;
        refreshDirtyUI();
      });
      wrap.appendChild(dice);
    }
    bind(input);
    ctrl.appendChild(wrap);
  } else if (f.type === "number") {
    const input = h('<input type="number" data-cfg="' + esc(f.key) + '" value="' + esc(CFG.values[f.key] || "") + '" ' +
      (f.min !== undefined ? 'min="' + f.min + '"' : "") + (f.max !== undefined ? ' max="' + f.max + '"' : "") +
      (f.step ? ' step="' + f.step + '"' : "") + ' placeholder="' + esc(f.example || "") + '">');
    bind(input);
    ctrl.appendChild(input);
  } else {
    const input = h('<input type="text" data-cfg="' + esc(f.key) + '" value="' + esc(CFG.values[f.key] || "") + '" placeholder="' + esc(f.example || "") + '">');
    bind(input);
    ctrl.appendChild(input);
    if (f.presets) {
      const chips = h('<div class="preset-chips"></div>');
      f.presets.forEach((p) => {
        const chip = h('<button class="chip">' + esc(p.label) + "</button>");
        chip.addEventListener("click", () => { input.value = p.value; CFG.values[f.key] = p.value; refreshDirtyUI(); });
        chips.appendChild(chip);
      });
      ctrl.appendChild(chips);
    }
  }
  return el;
}

async function saveConfig() {
  const btn = document.getElementById("cfg-save");
  const allFields = {};
  CFG.groups.forEach((g) => g.fields.forEach((f) => { allFields[f.key] = f; }));
  const values = {};
  Object.keys(CFG.values).forEach((k) => {
    const field = allFields[k];
    const v = CFG.values[k];
    if (field && field.type === "password" && v === "") return; // 留空 = 不修改
    values[k] = v;
  });
  btn.disabled = true;
  try {
    const res = await api("POST", "/api/config/save", { values });
    if (!res.ok) {
      const slot = document.getElementById("cfg-err-slot");
      if (slot) {
        slot.innerHTML = '<div class="cfg-err-list">❌ 保存失败，请修正后再试：<br>· ' +
          (res.errors || []).map((e) => esc(e)).join("<br>· ") + "</div>";
        slot.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      toast("有 " + (res.errors || []).length + " 项配置未通过检查", true);
      return;
    }
    const live = (res.applied_live || []).length;
    const restart = res.need_restart || [];
    let msg = "✅ 已保存 " + res.saved.length + " 项配置";
    if (live) msg += "，其中 " + live + " 项已即时生效";
    toast(msg, "ok");
    if (restart.length) {
      toast("⚠️ 以下需要重启控制台才生效：" + restart.join("、"), true);
    } else {
      toast("全部修改无需重启，已即时生效", "ok");
    }
    // 重载表单数据（初始值同步），保留当前分区
    const keep = CFG.active;
    await loadConfigForm("g-" + keep);
    refreshOverview();
  } catch (e) { /* 失败已 toast */ }
  btn.disabled = false;
}
// ---------------------------------------------------------------- 定时任务
async function initSchedulerMenu() {
  const btn = $("#scheduler-btn");
  const menu = $("#scheduler-menu");
  btn.addEventListener("click", async () => {
    menu.classList.toggle("open");
    if (!menu.classList.contains("open")) return;
    try {
      const data = await api("GET", "/api/scheduler");
      menu.innerHTML = "";
      (data.jobs || []).forEach((j) => {
        const item = h('<button class="menu-item"><span>' + esc(j.id) + '<br><span class="sub">' + esc(j.desc) + '</span></span><span class="tag tag-blue">运行</span></button>');
        item.addEventListener("click", async (ev) => {
          ev.stopPropagation();
          try {
            const res = await api("POST", "/api/scheduler/run", { job_id: j.id });
            (res.replies || []).forEach((r) => toast("⏱ " + (r.text ? r.text.slice(0, 60) : "已生成卡片")));
            menu.classList.remove("open");
          } catch (e) { /* toast */ }
        });
        menu.appendChild(item);
      });
    } catch (e) {
      menu.innerHTML = '<div class="menu-item">加载失败，请稍后再试</div>';
    }
  });
  document.addEventListener("click", (ev) => {
    if (!menu.contains(ev.target) && ev.target !== btn) menu.classList.remove("open");
  });
}

// ---------------------------------------------------------------- 启动
async function init() {
  try {
    const data = await api("GET", "/api/bots");
    STATE.bots = data.bots || [];
  } catch (e) {
    MAIN().innerHTML = '<div class="panel"><div class="empty-tip">服务暂时不可用，请确认控制台已启动后刷新页面。</div></div>';
    return;
  }
  renderSidebar();
  initSchedulerMenu();
  showOverview();
}

document.addEventListener("DOMContentLoaded", init);
