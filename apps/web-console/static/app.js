/* ============================================================================
   统一机器人套件 · 控制台前端
   零依赖 vanilla JS / hash 路由 / 深色侧栏 + 浅色工作区
   ========================================================================== */
"use strict";

/* ---------------------------------------------------------------- 图标库 */
const ICONS = {
  dashboard: '<rect width="7" height="9" x="3" y="3" rx="1.5"/><rect width="7" height="5" x="14" y="3" rx="1.5"/><rect width="7" height="9" x="14" y="12" rx="1.5"/><rect width="7" height="5" x="3" y="16" rx="1.5"/>',
  package: '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
  send: '<path d="M14.5 21.7a.5.5 0 0 0 .94-.03l6.5-19a.5.5 0 0 0-.63-.63l-19 6.5a.5.5 0 0 0-.03.94l7.93 3.18a2 2 0 0 1 1.11 1.11z"/><path d="m21.85 2.15-10.94 10.94"/>',
  globe: '<circle cx="12" cy="12" r="9.5"/><path d="M12 2.5a14.5 14.5 0 0 0 0 19 14.5 14.5 0 0 0 0-19"/><path d="M2.5 12h19"/>',
  key: '<path d="M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z"/><circle cx="16.5" cy="7.5" r=".6" fill="currentColor"/>',
  scroll: '<path d="M8 21h12a2 2 0 0 0 2-2v-2H10v2a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v3h4"/><path d="M19 17V5a2 2 0 0 0-2-2H4"/><path d="M15 8h-5"/><path d="M15 12h-5"/>',
  settings: '<path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/>',
  message: '<path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/>',
  feather: '<path d="M12.67 19a2 2 0 0 0 1.416-.588l6.154-6.172a6 6 0 0 0-8.49-8.49L5.586 9.914A2 2 0 0 0 5 11.328V18a1 1 0 0 0 1 1z"/><path d="M16 8 2 22"/><path d="M17.5 15H9"/>',
  clipboard: '<rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="m9 14 2 2 4-4"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  radar: '<path d="M19.07 4.93A10 10 0 0 0 6.99 3.34"/><path d="M4 6h.01"/><path d="M2.29 9.62A10 10 0 1 0 21.31 8.35"/><path d="M16.24 7.76A6 6 0 1 0 8.23 16.67"/><path d="M12 18h.01"/><path d="M17.99 11.66A6 6 0 0 1 15.77 16.67"/><circle cx="12" cy="12" r="2"/><path d="m13.41 10.59 5.66-5.66"/>',
  wallet: '<path d="M19 7V4a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15a1 1 0 0 1 1 1v4h-3a2 2 0 0 0 0 4h3a1 1 0 0 0 1-1v-2a1 1 0 0 0-1-1"/><path d="M3 5v14a2 2 0 0 0 2 2h15a1 1 0 0 0 1-1v-4"/>',
  folder: '<path d="m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2"/>',
  alarm: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2 2"/><path d="M5 3 2 6"/><path d="m22 6-3-3"/><path d="M6.38 18.7 4 21"/><path d="M17.64 18.67 20 21"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  inbox: '<polyline points="22 12 16 12 14 15 10 15 8 12 2 12"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.2-4.2"/>',
  rss: '<path d="M4 11a9 9 0 0 1 9 9"/><path d="M4 4a16 16 0 0 1 16 16"/><circle cx="5" cy="19" r="1"/>',
  activity: '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>',
  table: '<path d="M12 3v18"/><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M3 9h18"/><path d="M3 15h18"/>',
  "chevron-down": '<path d="m6 9 6 6 6-6"/>',
  "chevron-right": '<path d="m9 18 6-6-6-6"/>',
  plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
  refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
  moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/>',
  menu: '<path d="M3 6h18"/><path d="M3 12h18"/><path d="M3 18h18"/>',
  x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
  trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  play: '<polygon points="6 3 20 12 6 21 6 3"/>',
  pause: '<rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/>',
  rotate: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
  eraser: '<path d="m7 21-4.3-4.3c-1-1-1-2.5 0-3.4l9.6-9.6c1-1 2.5-1 3.4 0l5.6 5.6c1 1 1 2.5 0 3.4L13 21"/><path d="M22 21H7"/><path d="m5 11 9 9"/>',
  zap: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
  sparkles: '<path d="m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"/><path d="M5 3v4"/><path d="M19 17v4"/><path d="M3 5h4"/><path d="M17 19h4"/>',
  "arrow-down": '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
  "arrow-up": '<path d="M12 19V5"/><path d="m5 12 7-7 7 7"/>',
  "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  "check-circle": '<circle cx="12" cy="12" r="9.5"/><path d="m8.5 12 2.5 2.5 5-5"/>',
  alert: '<path d="m10.29 3.86-8.18 14.1A2 2 0 0 0 3.82 21h16.36a2 2 0 0 0 1.71-3.04l-8.18-14.1a2 2 0 0 0-3.42 0Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
  info: '<circle cx="12" cy="12" r="9.5"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
  bot: '<path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/>',
  cpu: '<rect width="16" height="16" x="4" y="4" rx="2"/><rect width="6" height="6" x="9" y="9" rx="1"/><path d="M15 2v2"/><path d="M15 20v2"/><path d="M2 15h2"/><path d="M2 9h2"/><path d="M20 15h2"/><path d="M20 9h2"/><path d="M9 2v2"/><path d="M9 20v2"/>',
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5V19A9 3 0 0 0 21 19V5"/><path d="M3 12A9 3 0 0 0 21 12"/>',
  clock: '<circle cx="12" cy="12" r="9.5"/><path d="M12 7v5l3 1.8"/>',
  shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
  lock: '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
  eye: '<path d="M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0"/><circle cx="12" cy="12" r="3"/>',
  "eye-off": '<path d="M10.73 5.08A10.43 10.43 0 0 1 12 5c7 0 10 7 10 7a13.16 13.16 0 0 1-1.67 2.68"/><path d="M6.61 6.61A13.5 13.5 0 0 0 2 12s3 7 10 7a9.74 9.74 0 0 0 5.39-1.61"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/><path d="m2 2 20 20"/>',
  dice: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M8 8h.01"/><path d="M16 8h.01"/><path d="M8 16h.01"/><path d="M16 16h.01"/><path d="M12 12h.01"/>',
  filter: '<polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3"/>',
  edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4Z"/>',
  layers: '<path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 12.18-9.17 4.16a2 2 0 0 1-1.66 0L2 12.18"/><path d="m22 17.18-9.17 4.16a2 2 0 0 1-1.66 0L2 17.18"/>',
  user: '<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
  calendar: '<rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>',
  tag: '<path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"/><circle cx="7.5" cy="7.5" r=".6" fill="currentColor"/>',
  "corner-down-left": '<path d="m9 10-5 5 5 5"/><path d="M20 4v7a4 4 0 0 1-4 4H4"/>',
  "file-text": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
};

function icon(name, cls) {
  const body = ICONS[name] || ICONS.info;
  return '<svg class="' + (cls || "") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>";
}

/* ---------------------------------------------------------------- 基础工具 */
const $ = (sel, el) => (el || document).querySelector(sel);
const MAIN = () => $("#main");

const STATE = {
  bots: [],
  current: null,
  queueTimer: null,
  queueToken: 0,
  bootId: "",
  generation: 0,
  searchQuery: "",
  collapsed: {},
  _attnTimer: null,
  fxHidden: false,   // 是否隐藏「数据变化」脚注（用户点过「不再提示」）
};

// 模块管理页的状态
const MODULES = { items: [], status: [] };

function loadUiPrefs() {
  try {
    STATE.fxHidden = localStorage.getItem("fx_hidden") === "1";
  } catch (e) { /* 忽略 */ }
}

const PLATFORM_META = {
  wechat: { label: "微信机器人", short: "微信", icon: "message", cls: "wechat", cfgGroup: "wechat" },
  telegram: { label: "Telegram 机器人", short: "Telegram", icon: "send", cls: "telegram", cfgGroup: "telegram" },
  feishu: { label: "飞书机器人", short: "飞书", icon: "feather", cls: "feishu", cfgGroup: "feishu" },
  core: { label: "通用能力", short: "通用", icon: "layers", cls: "core", cfgGroup: "basic" },
};

const CFG_ICON = { basic: "shield", console: "cpu", wechat: "message", telegram: "send", feishu: "feather", sources: "rss" };

const BOT_ICON = {
  "wx-work-copilot": "clipboard",
  "wx-social-crm": "users",
  "wx-group-radar": "radar",
  "wx-quick-ledger": "wallet",
  "wx-file-secretary": "folder",
  "wx-life-cron": "alarm",
  "wx-habit-coach": "activity",
  "wx-budget-guard": "shield",
  "wx-subscription-keeper": "repeat",
  "wx-vehicle-keeper": "calendar",
  "wx-shopping-list": "package",
  "wx-recipe-book": "file-text",
  "tg-restricted-relay": "repeat",
  "tg-omni-collector": "inbox",
  "tg-deep-search": "search",
  "tg-rss-monitor": "rss",
  "tg-infra-watch": "activity",
  "tg-link-toolbox": "globe",
  "tg-keyword-radar": "radar",
  "tg-release-watch": "tag",
  "tg-media-indexer": "layers",
  "tg-form-collector": "users",
  "feishu-domain-guard": "globe",
  "feishu-vault-sync": "key",
  "feishu-bitable-reporter": "table",
  "feishu-contract-guard": "file-text",
  "feishu-asset-ledger": "cpu",
  "feishu-oncall-roster": "calendar",
  "core-help-center": "info",
  "core-omni-search": "search",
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
    const m = String(msg).match(/^\w+(?:Error|Exception):\s*(.*)$/);
    if (m && m[1]) msg = m[1];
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

function h(html) {
  const t = document.createElement("template");
  t.innerHTML = String(html).trim();
  return t.content.firstChild;
}

function inlineMd(md) {
  return esc(md).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

/* 卡片 markdown：支持 **加粗** 与 | 表格 |（飞书卡片里表格就是这么写的） */
function mdToHtml(md) {
  const text = String(md === null || md === undefined ? "" : md);
  if (!text) return '<div class="md-line">&nbsp;</div>';
  const out = [];
  let buf = [];
  const flushTable = () => {
    if (!buf.length) return;
    const rows = buf.map((r) => r.trim().replace(/^\|/, "").replace(/\|$/, "")
      .split("|").map((c) => c.trim()));
    const head = rows[0] || [];
    const body = rows.slice(2); // 第 2 行是 |---|---| 分隔行
    out.push('<div class="md-table-wrap"><table class="md-table"><thead><tr>' +
      head.map((c) => "<th>" + inlineMd(c) + "</th>").join("") +
      "</tr></thead><tbody>" +
      body.map((r) => "<tr>" + head.map((_, i) => "<td>" + inlineMd(r[i] || "") + "</td>").join("") + "</tr>").join("") +
      "</tbody></table></div>");
    buf = [];
  };
  text.split("\n").forEach((line) => {
    if (/^\s*\|.*\|\s*$/.test(line)) { buf.push(line); return; }
    flushTable();
    out.push('<div class="md-line">' + (inlineMd(line) || "&nbsp;") + "</div>");
  });
  flushTable();
  return out.join("");
}

function toast(msg, kind) {
  const holder = $("#toast-holder");
  if (!holder) return;
  const type = kind === true ? "err" : (kind === "ok" ? "ok" : "info");
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.innerHTML = icon(type === "err" ? "alert" : type === "ok" ? "check-circle" : "info", "t-ico") + '<div class="t-body"></div>';
  $(".t-body", el).textContent = msg;
  holder.appendChild(el);
  while (holder.children.length > 4) holder.firstChild.remove();
  requestAnimationFrame(() => el.classList.add("show"));
  setTimeout(() => {
    el.classList.add("hide");
    setTimeout(() => el.remove(), 280);
  }, kind === true ? 4600 : 2800);
}

function modal(html) {
  const holder = $("#modal-holder");
  const mask = document.createElement("div");
  mask.className = "modal-mask";
  mask.innerHTML = '<div class="modal" role="dialog" aria-modal="true">' + html + "</div>";
  mask.addEventListener("click", (ev) => { if (ev.target === mask) mask.remove(); });
  holder.appendChild(mask);
  const focusable = mask.querySelector("input, select, textarea, button");
  if (focusable) setTimeout(() => focusable.focus(), 60);
  return mask;
}

function closeTopModal() {
  const masks = document.querySelectorAll(".modal-mask");
  if (masks.length) masks[masks.length - 1].remove();
  return masks.length > 0;
}

async function withBusy(btn, fn) {
  if (!btn || btn.classList.contains("loading")) return undefined;
  btn.classList.add("loading");
  btn.disabled = true;
  try {
    return await fn();
  } finally {
    btn.classList.remove("loading");
    btn.disabled = false;
  }
}

function stopQueueTimer() {
  if (STATE.queueTimer) { clearInterval(STATE.queueTimer); STATE.queueTimer = null; }
  STATE.queueToken++;
}

/* ---------------------------------------------------------------- 路由 */
function parseRoute() {
  const raw = String(location.hash || "").replace(/^#\/?/, "");
  if (!raw) return { name: "overview" };
  const parts = raw.split("/").filter(Boolean).map((p) => {
    try { return decodeURIComponent(p); } catch (e) { return p; }
  });
  const head = parts[0];
  if (head === "bot" && parts[1]) return { name: "bot", id: parts[1] };
  if (head === "allbot" && parts[1]) return { name: "allbot", id: parts[1] };
  if (head === "modules") return { name: "modules" };
  if (head === "table" && parts[1]) return { name: "table", table: parts[1] };
  if (head === "config") return { name: "config", group: parts[1] || null };
  if (["overview", "export", "queue", "audit"].indexOf(head) >= 0) return { name: head };
  return { name: "overview" };
}

function routeKey(r) {
  if (r.name === "bot") return r.id;
  if (r.name === "table") return "table:" + r.table;
  return r.name;
}

function go(path, replace) {
  const target = "#/" + String(path).replace(/^\/+/, "");
  if (location.hash === target) { renderRoute(); return; }
  if (replace) {
    history.replaceState(null, "", target);
    renderRoute();
  } else {
    location.hash = target;
  }
}

function renderRoute() {
  const r = parseRoute();
  stopQueueTimer();
  closeSidebar();
  MAIN().classList.remove("no-scroll");

  const key = routeKey(r);
  STATE.activeKey = key;
  // 只展开当前项所在分组；有变化时重绘侧栏
  if (syncSidebarGroups(key)) renderSidebar();
  setActiveSide(key);

  if (r.name === "bot") {
    const bot = STATE.bots.find((b) => b.bot_id === r.id);
    if (bot) return showBot(bot);
    go("overview", true);
    return undefined;
  }
  if (r.name === "allbot") return showAllbot(r.id);
  if (r.name === "modules") return showModules();
  if (r.name === "export") return showExport();
  if (r.name === "queue") return showQueue();
  if (r.name === "table") return showTable(r.table);
  if (r.name === "audit") return showAudit();
  if (r.name === "config") return showConfig(r.group);
  return showOverview();
}

function setCrumb(parts) {
  const el = $("#crumb");
  if (!el) return;
  el.innerHTML = parts.map((p, i) => {
    const last = i === parts.length - 1;
    return last ? "<b>" + esc(p) + "</b>" : "<span>" + esc(p) + "</span><span class=\"sep\">/</span>";
  }).join("");
}

/* ---------------------------------------------------------------- 侧栏 */
const NAV_ITEMS = [
  { key: "overview", icon: "dashboard", name: "总览", path: "overview" },
  { key: "export", icon: "package", name: "导出包预览", path: "export" },
  { key: "queue", icon: "send", name: "转发队列", path: "queue" },
  { key: "table:域名资产表", icon: "globe", name: "域名资产表", path: "table/域名资产表" },
  { key: "table:账号资产表", icon: "key", name: "账号资产表", path: "table/账号资产表" },
  { key: "modules", icon: "layers", name: "模块管理", path: "modules" },
  { key: "audit", icon: "scroll", name: "审计日志", path: "audit" },
  { key: "config", icon: "settings", name: "设置", path: "config" },
];

/* 当前项属于哪个侧栏分组 */
function groupOfKey(key) {
  if (!key) return "console";
  const bot = STATE.bots.find((b) => b.bot_id === key);
  if (bot) return bot.platform;
  if (NAV_ITEMS.some((it) => it.key === key)) return "console";
  return "console";
}

/* 进页面时只展开当前项所在分组，其余收起；搜索态由 renderSidebar 强制展开 */
function syncSidebarGroups(activeKey) {
  const gid = groupOfKey(activeKey);
  const next = {};
  ["console"].concat(Object.keys(PLATFORM_META)).forEach((id) => { next[id] = (id !== gid); });

  const keys = Object.keys(next);
  const same = keys.length === Object.keys(STATE.collapsed).length &&
    keys.every((k) => !!STATE.collapsed[k] === next[k]);
  if (same) return false;

  STATE.collapsed = next;
  return true;
}

/* 搜索时把所有分组临时展开（清空搜索后由 syncSidebarGroups 恢复单组） */
function expandAllGroups() {
  const next = {};
  ["console"].concat(Object.keys(PLATFORM_META)).forEach((id) => { next[id] = false; });
  STATE.collapsed = next;
}

function buildGroup(opts) {
  const { id, label, items, count } = opts;
  const collapsed = !!STATE.collapsed[id];
  const g = document.createElement("div");
  g.className = "sb-group";
  const head = document.createElement("button");
  head.className = "sb-gh" + (collapsed ? " collapsed" : "");
  head.setAttribute("data-group", id);
  head.innerHTML = '<svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>' +
    "<span>" + esc(label) + "</span>" +
    (count !== undefined ? '<span class="sb-count">' + count + "</span>" : "");
  head.addEventListener("click", () => {
    STATE.collapsed[id] = !STATE.collapsed[id];
    renderSidebar();
  });
  g.appendChild(head);
  if (!collapsed) {
    items.forEach((it) => {
      const btn = document.createElement("button");
      btn.className = "sb-item";
      btn.setAttribute("data-key", it.key);
      btn.title = it.name;
      btn.innerHTML = icon(it.icon, "ico") + '<span class="txt"></span>';
      $(".txt", btn).textContent = it.name;
      if (STATE.activeKey === it.key) btn.classList.add("active");
      btn.addEventListener("click", () => go(it.path));
      g.appendChild(btn);
    });
  }
  return g;
}

function renderSidebar() {
  const nav = $("#sb-nav");
  if (!nav) return;
  const q = (STATE.searchQuery || "").trim().toLowerCase();
  nav.innerHTML = "";

  const hit = (text) => !q || String(text).toLowerCase().indexOf(q) >= 0;

  const consoleItems = NAV_ITEMS.filter((it) => hit(it.name) || hit(it.key));
  if (consoleItems.length) {
    nav.appendChild(buildGroup({ id: "console", label: "控制台", items: consoleItems }));
  }

  Object.keys(PLATFORM_META).forEach((pf) => {
    const meta = PLATFORM_META[pf];
    const bots = STATE.bots
      .filter((b) => b.platform === pf)
      .filter((b) => !q || hit(b.name) || hit(b.bot_id) || hit(b.description));
    if (!bots.length) return;
    nav.appendChild(buildGroup({
      id: pf,
      label: meta.short,
      count: bots.length,
      items: bots.map((b) => ({
        key: b.bot_id,
        icon: BOT_ICON[b.bot_id] || "bot",
        name: b.name,
        path: "bot/" + b.bot_id,
      })),
    }));
  });

  if (!nav.children.length) {
    nav.appendChild(h('<div class="sb-empty">没有匹配的机器人<br>换个关键词试试</div>'));
  }
}

function setActiveSide(key) {
  STATE.activeKey = key;
  document.querySelectorAll(".sb-item").forEach((el) => {
    const on = el.getAttribute("data-key") === key;
    el.classList.toggle("active", on);
    if (on && el.parentElement) {
      // 让当前项在侧栏里可见（长列表时有用）
      const nav = $("#sb-nav");
      if (nav) {
        const r = el.getBoundingClientRect();
        const nr = nav.getBoundingClientRect();
        if (r.top < nr.top || r.bottom > nr.bottom) el.scrollIntoView({ block: "nearest" });
      }
    }
  });
}

function closeSidebar() {
  const sb = $("#sidebar");
  const scrim = $("#sb-scrim");
  if (sb) sb.classList.remove("open");
  if (scrim) scrim.classList.remove("show");
}

function initSidebar() {
  const input = $("#sb-search");
  const kbd = $("#sb-search-kbd");
  if (kbd && /Mac|iPhone|iPad/.test(navigator.platform || "")) kbd.textContent = "⌘K";

  let cursor = -1;
  const visibleItems = () => Array.prototype.slice.call(document.querySelectorAll("#sb-nav .sb-item"));

  input.addEventListener("input", () => {
    STATE.searchQuery = input.value;
    cursor = -1;
    // 搜索时展开所有分组；清空后回到「只展开当前分组」
    if (STATE.searchQuery.trim()) expandAllGroups();
    else syncSidebarGroups(STATE.activeKey);
    renderSidebar();
  });

  input.addEventListener("keydown", (ev) => {
    const items = visibleItems();
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (!items.length) return;
      cursor = ev.key === "ArrowDown"
        ? Math.min(cursor + 1, items.length - 1)
        : Math.max(cursor - 1, 0);
      items.forEach((el, i) => el.classList.toggle("kb", i === cursor));
      items[cursor].scrollIntoView({ block: "nearest" });
    } else if (ev.key === "Enter") {
      const target = items[cursor] || items[0];
      if (target) target.click();
      input.value = "";
      STATE.searchQuery = "";
      syncSidebarGroups(STATE.activeKey);
      renderSidebar();
      input.blur();
      cursor = -1;
    } else if (ev.key === "Escape") {
      input.value = "";
      STATE.searchQuery = "";
      syncSidebarGroups(STATE.activeKey);
      renderSidebar();
      input.blur();
      cursor = -1;
    }
  });

  document.addEventListener("keydown", (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "k") {
      ev.preventDefault();
      openSidebar();
      const sb = $("#sb-search");
      if (sb) { sb.focus(); sb.select(); }
    } else if (ev.key === "Escape") {
      if (!closeTopModal()) closeSidebar();
    }
  });

  const menuBtn = $("#tb-menu");
  if (menuBtn) menuBtn.addEventListener("click", openSidebar);
  const scrim = $("#sb-scrim");
  if (scrim) scrim.addEventListener("click", closeSidebar);
}

function openSidebar() {
  const sb = $("#sidebar");
  const scrim = $("#sb-scrim");
  if (sb) sb.classList.add("open");
  if (scrim) scrim.classList.add("show");
}

/* ---------------------------------------------------------------- 主题 */
function applyTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  try { localStorage.setItem("bs-theme", t); } catch (e) { /* 忽略 */ }
  const btn = $("#theme-btn");
  if (btn) {
    btn.innerHTML = icon(t === "dark" ? "sun" : "moon");
    btn.title = t === "dark" ? "切换到浅色" : "切换到深色";
  }
}

function initTheme() {
  let t = document.documentElement.getAttribute("data-theme");
  if (t !== "dark" && t !== "light") t = "light";
  applyTheme(t);
  const btn = $("#theme-btn");
  if (btn) {
    btn.addEventListener("click", () => {
      applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark");
    });
  }
}

/* ---------------------------------------------------------------- 通用片段 */
function pageHead(title, sub, actionsHtml) {
  return '<div class="page-head"><div class="ph-text">' +
    '<div class="page-title">' + esc(title) + "</div>" +
    (sub ? '<div class="page-sub">' + esc(sub) + "</div>" : "") +
    "</div>" +
    (actionsHtml ? '<div class="page-actions">' + actionsHtml + "</div>" : "") +
    "</div>";
}

function metricCell(opts) {
  return '<div class="metric ' + (opts.cls || "") + '">' +
    '<div class="mi">' + icon(opts.icon || "layers") + "</div>" +
    '<div class="mbody"><div class="mv">' + esc(opts.num) + '</div><div class="ml">' + esc(opts.lbl) + "</div></div>" +
    "</div>";
}

function emptyState(title, desc, actionHtml) {
  return '<div class="empty">' + icon("inbox") +
    "<b>" + esc(title) + "</b>" + (desc ? "<div>" + esc(desc) + "</div>" : "") +
    (actionHtml || "") + "</div>";
}

function skeletonBlock(kind) {
  if (kind === "table") {
    let rows = "";
    for (let i = 0; i < 6; i++) rows += '<div class="sk sk-row" style="height:34px"></div>';
    return '<div class="skeleton">' + rows + "</div>";
  }
  if (kind === "metrics") {
    let cells = "";
    for (let i = 0; i < 7; i++) cells += '<div class="sk sk-metric"></div>';
    return '<div class="sk-metrics">' + cells + "</div>";
  }
  let cards = "";
  for (let i = 0; i < 6; i++) cards += '<div class="sk sk-card"></div>';
  return '<div class="sk-grid">' + cards + "</div>";
}

/* 统计快照（用于「本次操作引起的变化」拆解） */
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
  if (bd) fx.push("数据 <b>" + (bd > 0 ? "+" : "") + bd + "</b> 条");
  for (const k of ["pending", "done", "failed", "skipped"]) {
    const d = (after.queue[k] || 0) - (before.queue[k] || 0);
    if (d) {
      const name = { pending: "待发送", done: "发送完成", failed: "失败任务", skipped: "跳过" }[k];
      fx.push("队列「" + name + "」<b>" + (d > 0 ? "+" : "") + d + "</b>");
    }
  }
  for (const [t, v] of Object.entries(after.tables || {})) {
    const d = v - (before.tables[t] || 0);
    if (d) fx.push("《" + t + "》<b>" + (d > 0 ? "+" : "") + d + "</b> 行");
  }
  // 审计条数是内部计数，每次操作必然 +1，展示出来只是噪音，故不列
  return fx;
}

/* ---------------------------------------------------------------- 卡片消息 */
function renderCardElement(e, botId) {
  if (!e || !e.tag) return null;
  if (e.tag === "markdown") {
    return h('<div class="md">' + mdToHtml(e.content || "") + "</div>");
  }
  if (e.tag === "hr") return h('<div class="card-hr"></div>');
  if (e.tag === "column_set") {
    const row = h('<div class="card-cols"></div>');
    (e.columns || []).forEach((c) => {
      const col = h('<div class="card-col"></div>');
      (c.elements || []).forEach((sub) => {
        const n = renderCardElement(sub, botId);
        if (n) col.appendChild(n);
      });
      row.appendChild(col);
    });
    return row;
  }
  if (e.tag === "collapsible_panel") {
    const box = h('<div class="card-collapse"><button class="cc-head">' + icon("chevron-right") +
      '<span></span></button><div class="cc-body"></div></div>');
    $(".cc-head span", box).textContent = (e.header && e.header.title && e.header.title.content) || "展开";
    const bodyEl = $(".cc-body", box);
    (e.elements || []).forEach((sub) => {
      const n = renderCardElement(sub, botId);
      if (n) bodyEl.appendChild(n);
    });
    if (e.expanded) box.classList.add("open");
    $(".cc-head", box).addEventListener("click", () => box.classList.toggle("open"));
    return box;
  }
  if (e.tag === "action") {
    const wrap = h('<div class="card-actions"></div>');
    (e.actions || []).forEach((btn) => {
      const b = h('<button class="btn btn-sm"></button>');
      b.textContent = (btn.text && btn.text.content) || "按钮";
      if (btn.type === "primary") b.classList.add("btn-primary");
      else if (btn.type === "danger") b.classList.add("btn-danger");
      b.addEventListener("click", () => withBusy(b, async () => {
        try {
          const res = await api("POST", "/api/card/callback", { bot_id: botId, value: btn.value });
          appendReplies(res.replies || []);
          toast("操作已执行", "ok");
          if (STATE.current && STATE.current.type === "table") refreshCurrent();
        } catch (err) { /* 已 toast */ }
      }));
      wrap.appendChild(b);
    });
    return wrap;
  }
  if (e.tag === "note") {
    const note = h('<div class="card-note"></div>');
    note.textContent = (e.elements || []).map((n) => n.content || "").join(" ｜ ");
    return note;
  }
  return null;
}

function renderCard(card, botId) {
  const head = (card && card.header) || {};
  const tpl = head.template || "blue";
  const title = head.title && head.title.content ? head.title.content : "卡片";
  const wrap = h(
    '<div class="msg-row"><div class="msg-avatar">' + icon("bot") + "</div>" +
    '<div class="msg-col"><div class="msg-bubble card-bubble"><div class="card-head tpl-' + esc(tpl) + '">' +
    icon("layers") + '<span></span></div><div class="card-body"></div></div></div></div>'
  );
  $(".card-head span", wrap).textContent = title;
  const bodyEl = $(".card-body", wrap);
  (card.elements || []).forEach((e) => {
    const node = renderCardElement(e, botId);
    if (node) bodyEl.appendChild(node);
  });
  return wrap;
}

function chatBody() { return $("#chat-body"); }

function isNearBottom(el) {
  return el.scrollHeight - el.scrollTop - el.clientHeight < 100;
}

function scrollChat(force) {
  const body = chatBody();
  if (!body) return;
  if (force || isNearBottom(body)) body.scrollTop = body.scrollHeight;
}

function appendReplies(replies) {
  const body = chatBody();
  if (!body) {
    replies.forEach((r) => {
      if (r.kind === "card" && r.card) toast("卡片：" + ((r.card.header && r.card.header.title && r.card.header.title.content) || "已生成"));
      else if (r.text) toast(r.text.slice(0, 80));
    });
    return;
  }
  const stick = isNearBottom(body);
  replies.forEach((r) => {
    const botId = (STATE.current && STATE.current.bot_id) || "";
    if (r.kind === "card" && r.card) {
      body.appendChild(renderCard(r.card, botId));
    } else if (r.kind === "keyboard" && r.keyboard) {
      body.appendChild(renderKeyboard(r, botId));
    } else {
      const row = h('<div class="msg-row"><div class="msg-avatar">' + icon("bot") + '</div><div class="msg-col"><div class="msg-bubble"></div></div></div>');
      $(".msg-bubble", row).textContent = r.text || "（空回复）";
      body.appendChild(row);
    }
  });
  if (stick) body.scrollTop = body.scrollHeight;
  updateScrollBtn();
  updateChatEmpty();
}

/* ------------------------------------------------ Telegram 内联键盘 */
/* Telegram 的交互形态是「消息 + 挂在消息下方的按钮行」，与飞书的卡片内按钮不同，
   所以单独一套渲染：按钮贴在气泡外侧，视觉上更接近真实 TG 客户端。 */
function renderKeyboard(reply, botId) {
  const row = h('<div class="msg-row"><div class="msg-avatar">' + icon("bot") + '</div><div class="msg-col">' +
    '<div class="msg-bubble kb-bubble"></div>' +
    '<div class="kb-wrap"></div></div></div>');
  $(".kb-bubble", row).textContent = reply.text || "（空回复）";
  const wrap = $(".kb-wrap", row);
  const rows = (reply.keyboard && reply.keyboard.inline_keyboard) || [];
  rows.forEach((cells) => {
    const line = h('<div class="kb-row"></div>');
    (cells || []).forEach((btn) => {
      if (!btn || !btn.text) return;
      if (btn.url) {
        const a = h('<a class="kb-btn kb-link" target="_blank" rel="noopener"></a>');
        a.textContent = btn.text;
        a.href = btn.url;
        line.appendChild(a);
        return;
      }
      const b = h('<button class="kb-btn"></button>');
      b.textContent = btn.text;
      if (btn.style === "danger") b.classList.add("kb-danger");
      else if (btn.style === "success") b.classList.add("kb-success");
      else if (btn.style === "primary") b.classList.add("kb-primary");
      b.addEventListener("click", () => withBusy(b, async () => {
        try {
          const res = await api("POST", "/api/card/callback", {
            bot_id: botId,
            value: { action: "tg_callback", data: btn.callback_data || "" },
          });
          appendReplies(res.replies || []);
          toast("操作已执行", "ok");
        } catch (err) { /* 已 toast */ }
      }));
      line.appendChild(b);
    });
    if (line.children.length) wrap.appendChild(line);
  });
  if (!wrap.children.length) wrap.remove();
  return row;
}

function updateScrollBtn() {
  const body = chatBody();
  const btn = $("#scroll-btn");
  if (!body || !btn) return;
  btn.classList.toggle("show", !isNearBottom(body));
}

/* 只有欢迎语时让内容垂直居中，避免大片空洞 */
function updateChatEmpty() {
  const body = chatBody();
  if (!body) return;
  body.classList.toggle("is-empty", body.querySelectorAll(".msg-row").length <= 1);
}

/* ---------------------------------------------------------------- 总览 */
async function showOverview() {
  stopQueueTimer();
  STATE.current = { type: "overview" };
  setCrumb(["控制台", "总览"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("机器人总览", "三大平台 " + (STATE.bots.length || "") + " 个机器人共享同一套数据底座，点击卡片即可体验",
      '<button class="btn" id="ov-refresh">' + icon("refresh") + "刷新</button>") +
    '<div id="ov-banner"></div>' +
    '<div id="ov-allbots"></div>' +
    '<div class="metrics" id="ov-stats"></div>' +
    '<div id="ov-groups">' + skeletonBlock("metrics") + skeletonBlock("cards") + "</div>" +
    "</div>";
  $("#ov-refresh").addEventListener("click", (ev) => withBusy(ev.currentTarget, refreshOverview));
  await refreshOverview();
}

/* ------------------------------------------------ 全能助手（allbot） */
/* allbot 是每个平台的统一入口：一条消息进来，路由层判断该交给哪个模块。
   这三个卡片是真实通道下的最终形态——用户只看到一个机器人。 */
function renderAllbots(list) {
  const holder = $("#ov-allbots");
  if (!holder) return;
  if (!list || !list.length) { holder.innerHTML = ""; return; }
  holder.innerHTML = '<div class="group-title">' + icon("layers") + "全能助手（统一入口）" +
    '<span class="gt-line"></span><span class="gt-meta">每个平台一个身份</span></div>';
  const grid = h('<div class="bot-grid"></div>');
  list.forEach((ab) => {
    const meta = PLATFORM_META[ab.platform] || { label: ab.platform, icon: "bot", cls: "wechat" };
    const card = h(
      '<div class="bot-card allbot-card">' +
      '<div class="bc-head"><div class="bc-icon ' + meta.cls + '">' + icon("layers") + "</div>" +
      '<div class="bc-main"><div class="bc-name"></div><div class="bc-id"></div></div>' +
      '<div class="bc-status on"><span class="st-dot"></span>已就绪</div></div>' +
      '<div class="bc-desc"></div>' +
      '<div class="bc-foot"><button class="btn btn-primary btn-sm">开始体验</button>' +
      '<button class="btn btn-sm btn-ghost btn-icon" title="查看路由到哪">' + icon("search") + "</button></div>" +
      "</div>"
    );
    $(".bc-name", card).textContent = ab.name;
    $(".bc-id", card).textContent = ab.bot_id;
    $(".bc-desc", card).textContent = ab.description || "";
    $(".bc-foot .btn-primary", card).addEventListener("click", () => go("allbot/" + ab.platform));
    $(".bc-foot .btn-ghost", card).addEventListener("click", () => showRouteHint(ab.platform));
    grid.appendChild(card);
  });
  holder.appendChild(grid);
}

async function showRouteHint(platform) {
  const t = toast("输入一句话，看看会路由到哪个模块…", false);
  try {
    const res = await api("POST", "/api/allbot/route", { platform: platform, text: "帮助" });
    const names = res.names || [];
    toast("「帮助」→ " + (names.join(" + ") || "兜底"), "ok");
  } catch (e) { /* 已 toast */ }
}

async function refreshOverview() {
  let s;
  try {
    s = await api("GET", "/api/overview/stats");
  } catch (e) { return; }
  if (!STATE.current || STATE.current.type !== "overview") return;

  const banner = $("#ov-banner");
  if (!banner) return;
  const ok = s.mode.level === "ok";
  banner.innerHTML = '<div class="mode-banner ' + (ok ? "ok" : "warn") + '">' +
    icon(ok ? "check-circle" : "alert") + "<span>" + esc(s.mode.text) + "</span></div>";

  const q = s.queue || {};
  const stats = [
    { lbl: "机器人", num: (s.bots || []).length, cls: "blue", icon: "bot" },
    { lbl: "资源库收录", num: s.resources || 0, cls: "blue", icon: "database" },
    { lbl: "队列待发送", num: q.pending || 0, cls: (q.pending || 0) ? "amber" : "", icon: "clock" },
    { lbl: "队列已完成", num: q.done || 0, cls: "green", icon: "check-circle" },
    { lbl: "域名资产", num: (s.tables || {})["域名资产表"] || 0, cls: "", icon: "globe" },
    { lbl: "账号资产", num: (s.tables || {})["账号资产表"] || 0, cls: "", icon: "key" },
    { lbl: "审计事件", num: s.audit_total || 0, cls: "", icon: "scroll" },
  ];
  $("#ov-stats").innerHTML = stats.map(metricCell).join("");

  // 全能助手区块
  try {
    const ab = await api("GET", "/api/allbots");
    renderAllbots(ab.allbots || []);
  } catch (e) { /* 忽略 */ }

  const holder = $("#ov-groups");
  holder.innerHTML = "";
  const groups = { wechat: [], telegram: [], feishu: [], core: [] };
  (s.bots || []).forEach((b) => {
    (groups[b.platform] || groups.core).push(b);
  });

  Object.keys(groups).forEach((pf) => {
    if (!groups[pf].length) return;
    const meta = PLATFORM_META[pf];
    const mode = (s.mode.modes || {})[pf] || "simulate";
    const connected = mode !== "simulate" && (s.mode.tokens || {})[pf];
    const stateTxt = mode === "simulate" ? "本地模拟" : connected ? "已接入真实通道" : "待配置真实通道";

    holder.appendChild(h('<div class="group-title">' + icon(meta.icon) + esc(meta.label) +
      '<span class="gt-line"></span><span class="gt-meta">' + esc(stateTxt) + " · " + groups[pf].length + " 个</span></div>"));

    const gridEl = h('<div class="bot-grid"></div>');
    groups[pf].forEach((b) => {
      const on = mode === "simulate" || connected;
      const card = h(
        '<div class="bot-card">' +
        '<div class="bc-head"><div class="bc-icon ' + meta.cls + '">' + icon(BOT_ICON[b.bot_id] || "bot") + "</div>" +
        '<div class="bc-main"><div class="bc-name"></div><div class="bc-id"></div></div>' +
        '<div class="bc-status ' + (on ? "on" : "off") + '"><span class="st-dot"></span>' + (on ? "运行中" : "待配置") + "</div></div>" +
        '<div class="bc-desc"></div>' +
        '<div class="bc-foot"><button class="btn btn-primary btn-sm">开始体验' + icon("arrow-right") + '</button>' +
        '<button class="btn btn-sm btn-ghost btn-icon" title="配置这个机器人">' + icon("settings") + "</button></div>" +
        "</div>"
      );
      $(".bc-name", card).textContent = b.name;
      $(".bc-id", card).textContent = b.bot_id;
      $(".bc-desc", card).textContent = b.description || "";
      $(".bc-foot .btn-primary", card).addEventListener("click", () => go("bot/" + b.bot_id));
      $(".bc-foot .btn-ghost", card).addEventListener("click", () => go("config/" + meta.cfgGroup));
      gridEl.appendChild(card);
    });
    holder.appendChild(gridEl);
  });
}

/* ---------------------------------------------------------------- 机器人对话 */
/* ---------------------------------------------------------------- 操作面板（按钮化） */
function actionFieldControl(f, idx) {
  const id = "af-" + idx;
  const label = '<label class="af-label" for="' + id + '">' + esc(f.label) +
    (f.required ? '<span class="af-req">*</span>' : "") + "</label>";
  const ph = esc(f.placeholder || "");
  const def = f.default !== undefined && f.default !== null ? String(f.default) : "";
  let ctrl;
  if (f.type === "select") {
    const opts = f.options || [];
    ctrl = '<select id="' + id + '">' + opts.map((o) =>
      '<option value="' + esc(o) + '"' + (o === def ? " selected" : "") + ">" +
      esc(o === "" ? "（不限）" : o) + "</option>").join("") + "</select>";
  } else if (f.type === "textarea") {
    ctrl = '<textarea id="' + id + '" rows="' + (f.rows || 4) + '" placeholder="' + ph + '">' + esc(def) + "</textarea>";
  } else {
    const t = f.type === "number" ? "number" : (f.type === "password" ? "password" : "text");
    ctrl = '<input id="' + id + '" type="' + t + '" placeholder="' + ph + '" value="' + esc(def) + '" autocomplete="off">';
  }
  return '<div class="af-row">' + label + ctrl + "</div>";
}

function runAction(bot, action) {
  if (!action) return;
  if (!action.fields || !action.fields.length) {
    sendChat(bot, action.template);
    return;
  }
  const fields = action.fields;
  const mask = modal(
    "<h3>" + esc(action.label) + "</h3>" +
    (action.desc ? '<div class="af-desc">' + esc(action.desc) + "</div>" : "") +
    '<div class="af-form">' + fields.map(actionFieldControl).join("") + "</div>" +
    '<div class="modal-foot"><button class="btn" id="af-cancel">取消</button>' +
    '<button class="btn btn-primary" id="af-ok">执行</button></div>'
  );
  const first = mask.querySelector("input, textarea, select");
  if (first) setTimeout(() => first.focus(), 60);

  const submit = () => {
    const vals = {};
    for (let i = 0; i < fields.length; i++) {
      const f = fields[i];
      const el = document.getElementById("af-" + i);
      let v = el ? String(el.value || "").trim() : "";
      if (v === "" && f.required) {
        toast("请填写「" + f.label + "」", true);
        if (el && el.focus) el.focus();
        return;
      }
      if (v === "" && f.default !== undefined && f.default !== null) v = String(f.default);
      vals[f.key] = v;
    }
    // [ ...{key}... ] 是可选块：块内字段全为空时整块删除，避免留下「续费价格=」这种残缺片段
    let text = action.template.replace(/\[([^\]]*)\]/g, (m, inner) => {
      const keys = (inner.match(/\{(\w+)\}/g) || []).map((k) => k.slice(1, -1));
      return keys.some((k) => (vals[k] || "").trim() !== "") ? inner : "";
    });
    Object.keys(vals).forEach((k) => {
      text = text.split("{" + k + "}").join(vals[k] || "");
    });
    // 只压缩行内空格，保留换行（粘贴群聊/笔记依赖换行结构）
    text = text.replace(/[ \t]+/g, " ").replace(/[ \t]+$/gm, "").trim();
    if (/\{[a-zA-Z_]+\}/.test(text)) {
      toast("这个动作的配置不完整，请反馈给维护者", true);
      return;
    }
    mask.remove();
    sendChat(bot, text);
  };

  $("#af-cancel", mask).addEventListener("click", () => mask.remove());
  $("#af-ok", mask).addEventListener("click", submit);
  mask.querySelectorAll("input").forEach((el) => {
    el.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") { ev.preventDefault(); submit(); }
    });
  });
  $("#af-ok", mask).focus();
}

function renderActionPanel(bot) {
  const actions = bot.actions || [];
  if (!actions.length) return "";
  const groups = {};
  const order = [];
  actions.forEach((a, i) => {
    const g = a.group || "常用";
    if (!groups[g]) { groups[g] = []; order.push(g); }
    groups[g].push({ a: a, i: i });
  });
  return order.map((g) =>
    '<div class="act-group"><div class="act-group-title">' + esc(g) + "</div>" +
    '<div class="act-grid">' + groups[g].map((item) => {
      const a = item.a;
      const needInput = a.fields && a.fields.length;
      return '<button class="act-btn" data-act="' + item.i + '" title="' + esc(a.desc || a.template) + '">' +
        icon(a.icon || "zap") + "<span>" + esc(a.label) + "</span>" +
        (needInput ? '<i class="act-dot" title="需要填写参数"></i>' : "") +
        "</button>";
    }).join("") + "</div></div>"
  ).join("");
}

function showBot(bot) {
  stopQueueTimer();
  STATE.current = { type: "bot", bot_id: bot.bot_id };
  const meta = PLATFORM_META[bot.platform] || {};
  setCrumb([meta.short || "机器人", bot.name]);
  MAIN().classList.add("no-scroll");

  const actionsHtml = renderActionPanel(bot);
  const actionCount = (bot.actions || []).length;

  const wrap = h('<div class="main-inner chat-wrap">' +
    '<div class="chat-panel">' +
    '<div class="chat-head"><div class="bot-avatar ' + (meta.cls || "") + '">' + icon(BOT_ICON[bot.bot_id] || "bot") + "</div>" +
    '<div style="min-width:0;flex:1"><div class="bot-name"></div><div class="bot-desc"></div></div>' +
    '<button class="btn btn-ghost btn-sm" id="chat-clear">' + icon("eraser") + "清空</button></div>" +
    '<div class="chat-body" id="chat-body"></div>' +
    '<button class="scroll-bottom" id="scroll-btn" title="回到最新">' + icon("arrow-down") + "</button>" +
    '<div class="chips-block"><div class="chips-label">' + icon("zap") +
    "操作面板（点按钮即可，带 <i class=\"act-dot\"></i> 的需要填参数）</div>" + actionsHtml + "</div>" +
    '<div class="composer"><div class="composer-box">' +
    '<textarea id="chat-input" rows="1" placeholder="输入指令或内容，Enter 发送，Shift+Enter 换行"></textarea>' +
    '<button class="btn btn-primary composer-send" id="chat-send" title="发送">' + icon("send") + "</button>" +
    "</div></div></div></div>");

  MAIN().innerHTML = "";
  MAIN().appendChild(wrap);

  $(".bot-name", wrap).textContent = bot.name;
  const tag = h('<span class="tag tag-grey tag-mono"></span>');
  tag.textContent = bot.bot_id;
  $(".bot-name", wrap).appendChild(tag);
  $(".bot-desc", wrap).textContent = bot.description || "";

  const body = $("#chat-body", wrap);
  const hello = h('<div class="msg-row"><div class="msg-avatar">' + icon("bot") + '</div><div class="msg-col"><div class="msg-bubble"></div></div></div>');
  $(".msg-bubble", hello).textContent =
    "你好，我是「" + bot.name + "」，运行在本地模拟通道。\n" +
    (actionCount
      ? "下方有 " + actionCount + " 个操作按钮，点一下就能用；也可以直接输入指令。\n\n"
      : "直接输入指令即可。\n\n") +
    "指令帮助：\n" + (bot.help_text || "");
  body.appendChild(hello);
  updateChatEmpty();

  wrap.querySelectorAll("[data-act]").forEach((el) => {
    el.addEventListener("click", () => {
      const idx = Number(el.getAttribute("data-act"));
      runAction(bot, (bot.actions || [])[idx]);
    });
  });

  $("#chat-clear", wrap).addEventListener("click", () => {
    body.innerHTML = "";
    toast("对话已清空（数据记录保留）", "ok");
  });

  const input = $("#chat-input", wrap);
  const autoSize = () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 148) + "px";
  };
  input.addEventListener("input", autoSize);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      const text = input.value.trim();
      if (text) sendChat(bot, text);
    }
  });
  $("#chat-send", wrap).addEventListener("click", () => {
    const text = input.value.trim();
    if (text) sendChat(bot, text);
  });

  body.addEventListener("scroll", updateScrollBtn, { passive: true });
  $("#scroll-btn", wrap).addEventListener("click", () => scrollChat(true));

  setTimeout(() => input.focus(), 80);
}

/* ------------------------------------------------ 全能助手对话页 */
/* allbot 的交互与单模块不同：用户不知道该用哪个模块，所以不做操作面板，
   而是把「这句话被路由到了谁」显式展示出来——这样才能验证路由是否正确。 */
function showAllbot(platform) {
  stopQueueTimer();
  STATE.current = { type: "allbot", platform: platform };
  const meta = PLATFORM_META[platform] || { label: platform, short: platform, cls: "wechat" };
  setCrumb(["控制台", meta.short + " 全能助手"]);

  const wrap = h('<div class="main-inner chat-wrap">' +
    '<div class="chat-panel">' +
    '<div class="chat-head"><div class="bot-avatar ' + (meta.cls || "") + '">' + icon("layers") + "</div>" +
    '<div style="min-width:0;flex:1"><div class="bot-name"></div><div class="bot-desc"></div></div>' +
    '<button class="btn btn-ghost btn-sm" id="chat-clear">' + icon("eraser") + "清空</button></div>" +
    '<div class="chat-body" id="chat-body"></div>' +
    '<button class="scroll-bottom" id="scroll-btn" title="回到最新">' + icon("arrow-down") + "</button>" +
    '<div class="chips-block"><div class="chips-label">' + icon("sparkles") + "试试这些（随便说，不用记指令）</div>" +
    '<div class="chips" id="allbot-chips"></div></div>' +
    '<div class="composer"><div class="composer-box">' +
    '<textarea id="chat-input" rows="1" placeholder="直接说一句话，我来判断该做什么"></textarea>' +
    '<button class="btn btn-primary composer-send" id="chat-send" title="发送">' + icon("send") + "</button>" +
    "</div></div></div></div>");

  MAIN().innerHTML = "";
  MAIN().appendChild(wrap);
  $(".bot-name", wrap).textContent = meta.short + " 全能助手";
  $(".bot-desc", wrap).textContent = "统一入口：一条消息进来，自动判断该交给哪个功能模块";

  const body = $("#chat-body", wrap);
  const hello = h('<div class="msg-row"><div class="msg-avatar">' + icon("bot") + '</div><div class="msg-col"><div class="msg-bubble"></div></div></div>');
  $(".msg-bubble", hello).textContent =
    "你好，我是「" + meta.short + " 全能助手」。\n" +
    "你直接说需求就行，不用记是哪个功能——我会自动判断该交给谁。\n" +
    "例如「午饭28」「心跳 web-01」「域名还有多久到期」「提醒我明天交房租」。";
  body.appendChild(hello);
  updateChatEmpty();

  // 示例：按平台给几句不同领域的话
  const samples = {
    telegram: ["状态", "心跳 web-01", "订阅 https://example.com/feed", "搜索 域名", "帮助"],
    wechat: ["午饭28", "提醒我明天交房租", "预算", "好友列表", "打卡 早起"],
    feishu: ["域名列表", "合同列表", "巡检周报", "排班表", "账号列表"],
  }[platform] || ["帮助"];
  const chipBox = $("#allbot-chips", wrap);
  samples.forEach((s) => {
    const b = h('<button class="chip"></button>');
    b.textContent = s;
    b.addEventListener("click", () => sendAllbot(platform, s));
    chipBox.appendChild(b);
  });

  $("#chat-clear", wrap).addEventListener("click", () => {
    body.innerHTML = "";
    toast("对话已清空", "ok");
  });

  const input = $("#chat-input", wrap);
  const autoSize = () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 148) + "px";
  };
  input.addEventListener("input", autoSize);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && !ev.shiftKey) {
      ev.preventDefault();
      const text = input.value.trim();
      if (text) sendAllbot(platform, text);
    }
  });
  $("#chat-send", wrap).addEventListener("click", () => {
    const text = input.value.trim();
    if (text) sendAllbot(platform, text);
  });

  body.addEventListener("scroll", updateScrollBtn, { passive: true });
  $("#scroll-btn", wrap).addEventListener("click", () => scrollChat(true));
  setTimeout(() => input.focus(), 80);
}

async function sendAllbot(platform, text) {
  const body = chatBody();
  const input = $("#chat-input");
  const sendBtn = $("#chat-send");
  if (!body) return;

  const row = h('<div class="msg-row me"><div class="msg-col"><div class="msg-bubble"></div></div></div>');
  $(".msg-bubble", row).textContent = text;
  body.appendChild(row);
  if (input) input.value = "";
  if (sendBtn) sendBtn.disabled = true;

  try {
    // 先问路由，后执行——这样能同时看到「交给谁」与「结果」
    let routed = null;
    try {
      routed = await api("POST", "/api/allbot/route", { platform: platform, text: text });
    } catch (e) { /* 忽略 */ }
    const res = await api("POST", "/api/allbot/message", { platform: platform, text: text });
    appendReplies(res.replies || []);
    if (routed && routed.names && routed.names.length) {
      const hint = h('<div class="msg-row"><div class="msg-avatar">' + icon("arrow-right") + '</div><div class="msg-col">' +
        '<div class="fx-route">路由到：' + esc(routed.names.join(" + ")) +
        (routed.mode === "merge" ? "（聚合）" : "") + "</div></div></div>");
      body.appendChild(hint);
    }
  } catch (e) {
    toast("发送失败，请稍后再试", true);
  } finally {
    if (sendBtn) sendBtn.disabled = false;
    body.scrollTop = body.scrollHeight;
    updateScrollBtn();
    updateChatEmpty();
  }
}

async function sendChat(bot, text) {
  const input = $("#chat-input");
  const sendBtn = $("#chat-send");
  const body = chatBody();
  if (!body) return;

  const stick = isNearBottom(body);
  const row = h('<div class="msg-row me"><div class="msg-avatar">' + icon("user") + '</div><div class="msg-col"><div class="msg-bubble"></div><div class="msg-meta"></div></div></div>');
  $(".msg-bubble", row).textContent = text;
  $(".msg-meta", row).textContent = "测试用户 · " + new Date().toLocaleTimeString("zh-CN");
  body.appendChild(row);
  if (stick) body.scrollTop = body.scrollHeight;
  updateScrollBtn();
  updateChatEmpty();

  if (input) { input.value = ""; input.style.height = "auto"; }
  if (sendBtn) sendBtn.disabled = true;

  const before = await snapshotStats(bot.bot_id);

  const typing = h('<div class="msg-row" id="typing-row"><div class="msg-avatar">' + icon("bot") + '</div>' +
    '<div class="msg-col"><div class="msg-bubble"><div class="typing"><i></i><i></i><i></i></div></div></div></div>');
  body.appendChild(typing);
  if (isNearBottom(body)) body.scrollTop = body.scrollHeight;
  updateScrollBtn();

  let failed = false;
  try {
    const res = await api("POST", "/api/message", { bot_id: bot.bot_id, text });
    const tr = $("#typing-row");
    if (tr) tr.remove();
    appendReplies(res.replies || []);
  } catch (err) {
    failed = true;
    const tr = $("#typing-row");
    if (tr) tr.remove();
    if (!err.handled) toast("发送失败，请稍后再试", true);
  }

  if (sendBtn) sendBtn.disabled = false;
  if (input) input.focus();

  if (!failed && !STATE.fxHidden) {
    const after = await snapshotStats(bot.bot_id);
    const fx = diffEffects(before, after);
    if (fx.length) {
      const box = h('<div class="effects-box"><span class="fx-txt">' + fx.join("　·　") + "</span>" +
        '<button class="fx-off" title="以后不再显示这类提示">不再提示</button></div>');
      $(".fx-off", box).addEventListener("click", () => {
        STATE.fxHidden = true;
        try { localStorage.setItem("fx_hidden", "1"); } catch (e) { /* 隐私模式忽略 */ }
        box.remove();
        toast("已关闭数据变化提示，刷新后也不再出现", "ok");
      });
      body.appendChild(box);
      if (isNearBottom(body)) body.scrollTop = body.scrollHeight;
      updateScrollBtn();
    }
  }
}

/* ---------------------------------------------------------------- 导出包预览 */
function showExport() {
  stopQueueTimer();
  STATE.current = { type: "export" };
  setCrumb(["控制台", "导出包预览"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("导出包解析与筛选", "解析 Telegram 导出包 result.json，筛选后一键入队转发；缺失文件会在发送时自动跳过") +
    '<div class="panel"><div class="panel-head"><div class="panel-title">' + icon("filter") + '筛选条件</div><span class="spacer"></span>' +
    '<button class="btn" id="exp-preview">' + icon("search") + "预览统计</button>" +
    '<button class="btn btn-primary" id="exp-enqueue">' + icon("inbox") + "按筛选入队</button></div>" +
    '<div class="filter-fields">' +
    '<div class="ff"><label>媒体类型</label><input id="f-type" placeholder="photo,video"></div>' +
    '<div class="ff"><label>ID 范围</label><input id="f-id" placeholder="100-200"></div>' +
    '<div class="ff"><label>起始日期</label><input id="f-from" placeholder="2025-09-01"></div>' +
    '<div class="ff"><label>截止日期</label><input id="f-to" placeholder="2025-10-31"></div>' +
    '<div class="ff"><label>关键词</label><input id="f-kw" placeholder="教程"></div>' +
    "</div></div>" +
    '<div class="panel"><div class="panel-head"><div class="panel-title">' + icon("layers") + '解析统计</div></div><div id="exp-stats">' + skeletonBlock("table") + "</div></div>" +
    '<div class="panel flush"><div class="panel-head"><div class="panel-title">' + icon("file-text") + '消息明细</div></div><div id="exp-msgs" style="padding:0 0 4px"></div></div>' +
    "</div>";

  $("#exp-preview").addEventListener("click", (ev) => withBusy(ev.currentTarget, () => loadExport(false)));
  $("#exp-enqueue").addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    const res = await api("POST", "/api/queue/enqueue", { expr: buildExpr() });
    toast("已入队 " + res.enqueued + " 条转发任务", "ok");
    await loadExport(true);
  }));
  loadExport(false);
}

function buildExpr() {
  const parts = [];
  const get = (id) => { const el = $("#" + id); return el ? el.value.trim() : ""; };
  if (get("f-type")) parts.push("type=" + get("f-type"));
  if (get("f-id")) parts.push("id=" + get("f-id"));
  if (get("f-from")) parts.push("from=" + get("f-from"));
  if (get("f-to")) parts.push("to=" + get("f-to"));
  if (get("f-kw")) parts.push("kw=" + get("f-kw"));
  return parts.join(" ");
}

async function loadExport(enqueueMode) {
  let stats;
  try {
    stats = await api("GET", "/api/export/preview?expr=" + encodeURIComponent(buildExpr()));
  } catch (e) { return; }

  const st = $("#exp-stats");
  if (!st) return;
  const cells = [
    { lbl: "解析消息", num: stats.parsed, cls: "blue", icon: "file-text" },
    { lbl: "筛选命中", num: stats.selected, cls: "blue", icon: "filter" },
    { lbl: "缺失媒体", num: stats.missing_count, cls: stats.missing_count ? "red" : "green", icon: "alert" },
  ];
  const typeChips = Object.entries(stats.by_type || {})
    .map(([k, v]) => '<span class="type-chip"><b>' + esc(k) + "</b><span>" + esc(v) + "</span></span>")
    .join("");
  st.innerHTML = '<div class="metrics" style="margin-bottom:12px">' + cells.map(metricCell).join("") + "</div>" +
    (typeChips ? '<div class="type-row"><span class="type-row-label">类型分布</span>' + typeChips + "</div>" : "") +
    (stats.missing_files && stats.missing_files.length
      ? '<div class="missing">缺失文件 ' + stats.missing_files.length + " 个（发送时自动跳过）：" + stats.missing_files.map((f) => esc(f)).join("、 ") + "</div>"
      : '<div class="ok-txt">无缺失媒体文件</div>');

  const holder = $("#exp-msgs");
  holder.innerHTML = "";
  if (!(stats.messages || []).length) {
    holder.appendChild(h(emptyState("导出包为空", "请把 Telegram 导出的 result.json 放到样例目录后重试")));
    return;
  }
  const selSet = new Set(stats.selected_ids || []);
  const tbl = h('<div class="table-wrap"><table class="data"><thead><tr><th>#</th><th>日期</th><th>类型</th><th>内容</th><th>媒体文件</th><th>选中</th></tr></thead><tbody></tbody></table></div>');
  const tbody = $("tbody", tbl);
  (stats.messages || []).forEach((m) => {
    const sel = selSet.has(m.msg_id);
    const tr = document.createElement("tr");
    tr.innerHTML = '<td class="cell-mono">' + esc(m.msg_id) + "</td>" +
      '<td class="cell-dim cell-nowrap">' + esc(m.date) + "</td>" +
      '<td><span class="tag ' + (m.media_type === "text" ? "tag-grey" : "tag-blue") + '">' + esc(m.media_type) + "</span></td>" +
      "<td>" + esc((m.text || "").slice(0, 60)) + "</td>" +
      '<td class="cell-mono">' + (m.media_path ? esc(m.media_path) + (m.media_exists ? ' <span class="ok-txt">✓</span>' : ' <span class="missing">✗ 缺失</span>') : "-") + "</td>" +
      "<td>" + (sel ? '<span class="tag tag-green">已选</span>' : '<span style="color:var(--text-3)">—</span>') + "</td>";
    tbody.appendChild(tr);
  });
  holder.appendChild(tbl);
  holder.appendChild(h('<div class="table-cap" style="padding:8px 14px 10px">共 ' + (stats.messages || []).length + " 条 · 命中 " + stats.selected + " 条</div>"));
  if (enqueueMode) toast("入队完成，可在「转发队列」查看", "ok");
}

/* ---------------------------------------------------------------- 转发队列 */
function showQueue() {
  STATE.current = { type: "queue" };
  setCrumb(["控制台", "转发队列"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("转发队列", "断点续传状态机：待发送 → 完成 / 退避重试 / 失败 / 跳过，可注入模拟失败与限流演示退避") +
    '<div class="panel"><div class="panel-head">' +
    '<button class="btn btn-primary" id="q-run">' + icon("play") + "处理一批（10）</button>" +
    '<button class="btn" id="q-pause">' + icon("pause") + "暂停</button>" +
    '<button class="btn" id="q-resume">' + icon("play") + "恢复</button>" +
    '<button class="btn" id="q-retry">' + icon("repeat") + "重试失败</button>" +
    '<button class="btn" id="q-recover">' + icon("rotate") + "断点恢复</button>" +
    '<button class="btn" id="q-clean">' + icon("eraser") + "清理已完成</button>" +
    '<span class="spacer"></span>' +
    '<button class="btn btn-danger" id="q-clear">' + icon("trash") + "清空</button>" +
    "</div>" +
    '<div class="filter-row" style="margin-bottom:12px">' +
    '<label>发送间隔</label><input id="q-interval" value="0.3" style="width:66px">' +
    '<label>失败率%</label><input id="q-fail" value="0" style="width:58px">' +
    '<label>限流率%</label><input id="q-flood" value="0" style="width:58px">' +
    '<button class="btn btn-sm" id="q-apply">应用</button>' +
    '<span class="tag tag-grey" id="q-paused" style="display:none">已暂停</span>' +
    "</div>" +
    '<div class="filter-row">' +
    '<label>本地目录入队</label><input id="q-dir" placeholder="./downloads" style="width:180px">' +
    '<button class="btn btn-sm" id="q-local">' + icon("folder") + "扫描入队</button>" +
    "</div>" +
    '<div class="metrics" id="q-stats" style="margin-top:14px;margin-bottom:0">' + skeletonBlock("metrics") + "</div></div>" +
    '<div class="panel flush"><div class="panel-head"><div class="panel-title">' + icon("list") + '任务明细</div><span class="spacer"></span><span class="tag tag-grey" id="q-count">—</span></div><div id="q-jobs"></div></div>' +
    "</div>";

  const bind = (id, path, msg, body) => {
    const el = $("#" + id);
    if (!el) return;
    el.addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
      const r = await api("POST", path, body || {});
      if (msg) toast(typeof msg === "function" ? msg(r) : msg, "ok");
      refreshQueue();
    }));
  };

  $("#q-run").addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    const res = await api("POST", "/api/queue/run", { n: 10 });
    const s = res.summary || {};
    toast("处理 " + (s.processed || 0) + " 条：完成 " + (s.sent || 0) +
      " · 退避 " + (s.retried || 0) + "（限流 " + (s.flood_waits || 0) + "）" +
      " · 失败 " + (s.failed || 0) + " · 跳过 " + (s.skipped || 0));
    refreshQueue();
  }));
  bind("q-pause", "/api/queue/pause", "队列已暂停，断点已保存");
  bind("q-resume", "/api/queue/resume", "队列已恢复");
  bind("q-retry", "/api/queue/retry_failed", (r) => "已把 " + r.recovered + " 条失败任务重新入队");
  bind("q-recover", "/api/queue/recover", (r) => "断点恢复：" + r.recovered + " 条中断任务已复位");
  bind("q-clean", "/api/queue/clear_finished", (r) => "已清理 " + r.cleared + " 条已完成任务");
  $("#q-clear").addEventListener("click", (ev) => {
    if (!confirm("确认清空整个转发队列？此操作不可恢复。")) return;
    withBusy(ev.currentTarget, async () => {
      const r = await api("POST", "/api/queue/clear", {});
      toast("已清空 " + r.cleared + " 条队列任务");
      refreshQueue();
    });
  });
  $("#q-apply").addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    const interval = parseFloat($("#q-interval").value || "0");
    const fail = parseInt($("#q-fail").value || "0", 10);
    const flood = parseInt($("#q-flood").value || "0", 10);
    await api("POST", "/api/queue/set_interval", { interval });
    await api("POST", "/api/queue/set_sim", { relay_sim_fail_rate: fail, relay_sim_flood_rate: flood });
    toast("已应用：间隔 " + interval + " 秒，失败率 " + fail + "%，限流率 " + flood + "%", "ok");
  }));
  $("#q-local").addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    const dir = $("#q-dir").value.trim();
    if (!dir) { toast("请先输入要扫描的目录路径", true); return; }
    const r = await api("POST", "/api/queue/enqueue_local", { dir });
    toast("扫描到 " + r.found + " 个媒体文件，已入队 " + r.enqueued + " 条", "ok");
    refreshQueue();
  }));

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
  let data;
  try {
    data = await api("GET", "/api/queue");
  } catch (e) { return; }
  if (!STATE.current || STATE.current.type !== "queue") return;
  const s = data.stats || {};

  const grid = $("#q-stats");
  if (!grid) return;
  grid.innerHTML = [
    { lbl: "待发送", num: s.pending || 0, cls: "blue", icon: "clock" },
    { lbl: "发送中", num: s.processing || 0, cls: "", icon: "send" },
    { lbl: "完成", num: s.done || 0, cls: "green", icon: "check-circle" },
    { lbl: "失败", num: s.failed || 0, cls: "red", icon: "alert" },
    { lbl: "跳过", num: s.skipped || 0, cls: "amber", icon: "corner-down-left" },
    { lbl: "合计", num: s.total || 0, cls: "", icon: "layers" },
  ].map(metricCell).join("");

  const paused = $("#q-paused");
  if (paused) paused.style.display = s.paused ? "inline-flex" : "none";
  const cnt = $("#q-count");
  if (cnt) cnt.textContent = (s.total || 0) + " 条";

  const holder = $("#q-jobs");
  holder.innerHTML = "";
  if (!(data.jobs || []).length) {
    holder.appendChild(h(emptyState("队列为空", "去「导出包预览」按筛选入队，或用上方本地目录扫描入队",
      '<button class="btn btn-primary btn-sm" id="q-empty-go">去导出包预览</button>')));
    const goBtn = $("#q-empty-go");
    if (goBtn) goBtn.addEventListener("click", () => go("export"));
    return;
  }

  const STATUS_CLS = { pending: "tag-blue", processing: "tag-yellow", done: "tag-green", failed: "tag-red", skipped: "tag-grey" };
  const STATUS_TXT = { pending: "待发送", processing: "发送中", done: "完成", failed: "失败", skipped: "跳过" };
  const tbl = h('<div class="table-wrap"><table class="data"><thead><tr><th>#</th><th>来源消息</th><th>类型</th><th>内容</th><th>状态</th><th>重试</th><th>说明</th></tr></thead><tbody></tbody></table></div>');
  const tbody = $("tbody", tbl);
  (data.jobs || []).slice(0, 60).forEach((j) => {
    const tr = document.createElement("tr");
    tr.innerHTML = '<td class="cell-mono">' + esc(j.id) + '</td><td class="cell-mono">' + esc(j.msg_id) + "</td><td>" +
      '<span class="tag tag-grey">' + esc(j.media_type || "文本") + "</span></td><td>" +
      esc((j.text || "").slice(0, 36) || j.media_path || "-") + '</td><td><span class="tag ' + (STATUS_CLS[j.status] || "tag-grey") + '">' +
      (STATUS_TXT[j.status] || esc(j.status)) + "</span></td><td class=\"cell-mono cell-dim\">" + (j.attempts || 0) + "/" + (j.flood_count || 0) + "</td><td class=\"cell-dim\">" +
      esc(j.last_error || "") + "</td>";
    tbody.appendChild(tr);
  });
  holder.appendChild(tbl);
}

/* ---------------------------------------------------------------- 多维表格 */
function showTable(name) {
  stopQueueTimer();
  STATE.current = { type: "table", table: name };
  const isDomain = name === "域名资产表";
  setCrumb(["控制台", isDomain ? "域名资产表" : "账号资产表"]);
  MAIN().classList.remove("no-scroll");

  const toolbar = isDomain
    ? '<button class="btn btn-primary" id="t-add">' + icon("plus") + "新增域名</button>" +
      '<button class="btn" id="t-inspect">' + icon("radar") + "立即巡检</button>"
    : '<button class="btn btn-primary" id="t-add">' + icon("plus") + "新增账号</button>" +
      '<input id="t-search" placeholder="搜索平台 / 账号 / 邮箱" style="width:200px"><button class="btn" id="t-search-btn">' + icon("search") + "搜索</button>";

  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead(isDomain ? "域名资产表" : "账号资产表",
      isDomain
        ? "临期预警自动流转：正常 → 30天内临期 → 7天内紧急 → 已过期；标记续费会顺延到期日期"
        : "凭证加密存储（ENC:v1），页面与接口只显示脱敏内容，绝不回显明文") +
    '<div class="panel flush"><div class="panel-head">' +
    '<span class="tag tag-grey" id="t-count">—</span><span class="spacer"></span>' + toolbar +
    '<button class="btn btn-icon" id="t-refresh" title="刷新">' + icon("refresh") + "</button></div>" +
    '<div id="t-body">' + skeletonBlock("table") + "</div></div></div>";

  $("#t-refresh").addEventListener("click", (ev) => withBusy(ev.currentTarget, () => loadTable(name)));
  $("#t-add").addEventListener("click", () => openRecordModal(name, null));
  if (isDomain) {
    $("#t-inspect").addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
      const res = await api("POST", "/api/domain/inspect", {});
      (res.replies || []).forEach((r) => toast(r.text ? r.text.slice(0, 70) : "巡检卡片已生成"));
      await loadTable(name);
    }));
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
  let data;
  try {
    data = await api("GET", "/api/table/" + encodeURIComponent(name) + "/records" + (q ? "?q=" + encodeURIComponent(q) : ""));
  } catch (e) { return; }
  if (!STATE.current || STATE.current.type !== "table" || STATE.current.table !== name) return;

  const cnt = $("#t-count");
  if (cnt) cnt.textContent = data.count + " 条记录";
  const holder = $("#t-body");
  if (!holder) return;
  holder.innerHTML = "";
  if (!(data.records || []).length) {
    holder.appendChild(h(emptyState("暂无记录", q ? "没有匹配「" + q + "」的结果，换个关键词试试" : "点击右上角「新增」录入第一条",
      '<button class="btn btn-primary btn-sm" id="t-empty-add">新增记录</button>')));
    const addBtn = $("#t-empty-add");
    if (addBtn) addBtn.addEventListener("click", () => openRecordModal(name, null));
    return;
  }

  const fieldKeys = (data.fields || []).map((f) => f.key);
  const tbl = h('<div class="table-wrap"><table class="data has-ops"><thead><tr>' +
    fieldKeys.map((k) => "<th>" + esc(k) + "</th>").join("") + "<th>操作</th></tr></thead><tbody></tbody></table></div>");
  const tbody = $("tbody", tbl);
  (data.records || []).forEach((r) => {
    const tr = document.createElement("tr");
    fieldKeys.forEach((k) => {
      const td = document.createElement("td");
      const v = r.fields[k];
      if (k === "预警状态" || k === "安全状态") {
        td.innerHTML = '<span class="tag ' + (STATUS_TAG[v] || "tag-grey") + '">' + esc(v || "-") + "</span>";
      } else if (k === "剩余天数" && v !== null && v !== undefined) {
        td.innerHTML = v < 0 ? '<span class="missing">过期 ' + (-v) + " 天</span>" : esc(v) + " 天";
        td.className = "cell-nowrap";
      } else if (k === "加密凭证/密码提示") {
        td.innerHTML = '<span class="cell-mono cell-dim">' + esc((v === null || v === undefined || v === "") ? "-" : String(v)) + "</span>";
      } else {
        const str = (v === null || v === undefined || v === "") ? "-" : String(v);
        if (k === "登录地址" || k === "备注" || k === "用途与备注") {
          td.innerHTML = '<span class="cell-trunc" title="' + esc(str) + '">' + esc(str) + "</span>";
        } else {
          td.textContent = str;
        }
        if (["到期日期", "最后巡检时间", "DNS托管", "注册商", "域名", "平台/服务名称", "分类标签", "自动续费", "2FA/验证方式"].indexOf(k) >= 0) {
          td.className = "cell-nowrap";
        }
      }
      tr.appendChild(td);
    });

    const tdOps = h('<td><div class="row-actions"></div></td>');
    const ops = $(".row-actions", tdOps);
    if (name === "域名资产表") {
      const renewBtn = h('<button class="btn btn-sm">标记续费</button>');
      renewBtn.addEventListener("click", () => withBusy(renewBtn, async () => {
        const res = await api("POST", "/api/card/callback", { bot_id: "feishu-domain-guard", value: { action: "domain_mark_renewed", record_id: r.id } });
        (res.replies || []).forEach((rp) => toast(rp.text ? rp.text.slice(0, 70) : "已标记续费", "ok"));
        await loadTable(name);
      }));
      ops.appendChild(renewBtn);

      // 只有「已续费待确认」才需要二次确认，其余状态不显示，避免按钮噪音
      const status = String(r.fields["预警状态"] || "");
      if (status.indexOf("续费待确认") >= 0) {
        const confirmBtn = h('<button class="btn btn-sm btn-ghost">' + icon("check") + "确认续费</button>");
        confirmBtn.addEventListener("click", () => withBusy(confirmBtn, async () => {
          await api("POST", "/api/message", { bot_id: "feishu-domain-guard", text: "确认续费 " + r.id });
          toast("已确认续费，状态恢复正常", "ok");
          await loadTable(name);
        }));
        ops.appendChild(confirmBtn);
      }
    }
    const editBtn = h('<button class="btn btn-sm btn-ghost" title="编辑">' + icon("edit") + "</button>");
    editBtn.addEventListener("click", () => openRecordModal(name, r));
    const delBtn = h('<button class="btn btn-sm btn-ghost" title="删除" style="color:var(--red)">' + icon("trash") + "</button>");
    delBtn.addEventListener("click", () => {
      if (!confirm("确认删除记录 #" + r.id + "？删除后不可恢复。")) return;
      withBusy(delBtn, async () => {
        await api("DELETE", "/api/table/" + encodeURIComponent(name) + "/records/" + r.id, {});
        toast("已删除 #" + r.id);
        await loadTable(name);
      });
    });
    ops.appendChild(editBtn);
    ops.appendChild(delBtn);
    tr.appendChild(tdOps);
    tbody.appendChild(tr);
  });
  holder.appendChild(tbl);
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
    "<h3>" + icon(isDomain ? "globe" : "key") + (rec ? "编辑记录 #" + rec.id : "新增" + name + "记录") + "</h3>" +
    '<div id="m-form">' +
    fields.map((f) => {
      const val = rec && rec.fields[f.key] !== undefined && rec.fields[f.key] !== null ? String(rec.fields[f.key]) : "";
      if (f.type === "select") {
        return '<div class="form-row"><label>' + esc(f.label) + '</label><select data-fk="' + esc(f.key) + '">' +
          '<option value="">未选择</option>' + f.options.map((o) => "<option" + (val === o ? " selected" : "") + ">" + esc(o) + "</option>").join("") + "</select></div>";
      }
      if (f.type === "password") {
        return '<div class="form-row"><label>' + esc(f.label) + '</label><input type="password" data-fk="' + esc(f.key) + '" autocomplete="new-password" value="" placeholder="' +
          (rec ? "留空表示不修改" : "输入后自动加密存储") + '"></div>';
      }
      return '<div class="form-row"><label>' + esc(f.label) + '</label><input type="' + f.type + '" data-fk="' + esc(f.key) + '" value="' + esc(f.type === "date" ? val.slice(0, 10) : val) + '"></div>';
    }).join("") + "</div>" +
    '<div class="modal-foot"><button class="btn" id="m-cancel">取消</button><button class="btn btn-primary" id="m-save">保存</button></div>'
  );

  $("#m-cancel", mask).addEventListener("click", () => mask.remove());
  $("#m-save", mask).addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    const collected = {};
    mask.querySelectorAll("[data-fk]").forEach((el) => {
      const k = el.getAttribute("data-fk");
      const v = el.value.trim();
      if (v !== "") collected[k] = v;
    });
    try {
      if (rec) {
        await api("PUT", "/api/table/" + encodeURIComponent(name) + "/records/" + rec.id, { fields: collected });
        toast("已保存修改", "ok");
      } else {
        await api("POST", "/api/table/" + encodeURIComponent(name), { fields: collected });
        toast("已新增记录" + (isDomain ? "，并自动完成巡检定级" : "，凭证已加密存储"), "ok");
      }
      mask.remove();
      await loadTable(name);
    } catch (err) { /* 校验错误已 toast */ }
  }));
}

/* ---------------------------------------------------------------- 审计 */
async function showAudit() {
  stopQueueTimer();
  STATE.current = { type: "audit" };
  setCrumb(["控制台", "审计日志"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("审计日志", "谁在什么时间做了什么；含密码或凭证的消息在落库前已自动脱敏",
      '<button class="btn" id="a-refresh">' + icon("refresh") + "刷新</button>") +
    '<div class="panel flush"><div class="panel-head"><div class="panel-title">' + icon("scroll") + '最近 120 条</div><span class="spacer"></span><span class="tag tag-grey" id="a-count">—</span></div><div id="a-body">' + skeletonBlock("table") + "</div></div></div>";
  $("#a-refresh").addEventListener("click", (ev) => withBusy(ev.currentTarget, renderAudit));
  await renderAudit();
}

async function renderAudit() {
  let data;
  try {
    data = await api("GET", "/api/audit");
  } catch (e) { return; }
  const holder = $("#a-body");
  if (!holder) return;
  holder.innerHTML = "";
  const list = data.audit || [];
  const cnt = $("#a-count");
  if (cnt) cnt.textContent = list.length + " 条";
  if (!list.length) {
    holder.appendChild(h(emptyState("还没有任何记录", "机器人的每次操作都会记在这里")));
    return;
  }
  const tbl = h('<div class="table-wrap"><table class="data"><thead><tr><th>时间</th><th>操作者</th><th>机器人</th><th>动作</th><th>详情</th></tr></thead><tbody></tbody></table></div>');
  const tbody = $("tbody", tbl);
  list.forEach((a) => {
    const tr = document.createElement("tr");
    tr.innerHTML = '<td class="cell-mono cell-dim cell-nowrap">' + esc(a.ts) + "</td><td>" + esc(a.actor) + '</td><td class="cell-mono cell-dim">' + esc(a.bot) +
      '</td><td><span class="tag tag-blue">' + esc(a.action) + '</span></td><td class="cell-dim">' + esc(a.detail) + "</td>";
    tbody.appendChild(tr);
  });
  holder.appendChild(tbl);
}

/* ---------------------------------------------------------------- 设置中心 */
let CFG = { groups: [], values: {}, initial: {}, active: null, collapsedGroups: {}, mode: null, loaded: false };

/* ------------------------------------------------ 模块管理页 */
/* allbot 架构的第二层：功能模块。每个模块有开关，决定是否参与 allbot 路由；
   还可以给单个模块配独立 token（配了会自动脱离 allbot）。
   开关存数据库，保存即生效，不用重启。 */
async function showModules() {
  stopQueueTimer();
  STATE.current = { type: "modules" };
  setCrumb(["控制台", "模块管理"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("模块管理", "控制哪些功能模块接入全能助手（allbot）。改动保存后立即生效，不用重启",
      '<button class="btn" id="mod-refresh">' + icon("refresh") + "刷新</button>") +
    '<div id="mod-status"></div>' +
    '<div id="mod-groups"></div>' +
    "</div>";
  $("#mod-refresh").addEventListener("click", (ev) => withBusy(ev.currentTarget, showModules));
  await loadModules();
}

async function loadModules() {
  let data;
  try {
    data = await api("GET", "/api/module/switches");
  } catch (e) { return; }
  MODULES.items = data.modules || [];
  MODULES.status = data.status || [];
  renderModuleStatus();
  renderModuleGroups();
}

function renderModuleStatus() {
  const wrap = $("#mod-status");
  if (!wrap) return;
  const st = MODULES.status || [];
  const label = { telegram: "Telegram", wechat: "微信", feishu: "飞书" };
  const cells = st.map((s) => {
    const on = s.member_count > 0;
    const off = s.standalone_count > 0;
    return '<div class="mod-stat">' +
      '<div class="ms-name">' + esc(label[s.platform] || s.platform) + " 全能助手</div>" +
      '<div class="ms-nums"><span class="ms-on">' + s.member_count + "</span> 个接入" +
      (off ? " ｜ <span class=\"ms-off\">" + s.standalone_count + "</span> 个独立身份" : "") +
      " ｜ " + (s.token_set ? "凭证已配" : "凭证未配") + "</div>" +
      "</div>";
  }).join("");
  wrap.innerHTML = '<div class="mod-status">' + cells + "</div>";
}

function renderModuleGroups() {
  const holder = $("#mod-groups");
  if (!holder) return;
  holder.innerHTML = "";
  const groups = { wechat: [], telegram: [], feishu: [], core: [] };
  MODULES.items.forEach((m) => (groups[m.platform] || groups.core).push(m));
  const order = ["telegram", "wechat", "feishu", "core"];

  order.forEach((pf) => {
    const list = groups[pf];
    if (!list.length) return;
    const meta = PLATFORM_META[pf] || { label: pf, icon: "bot" };
    const onCount = list.filter((m) => m.in_allbot).length;
    holder.appendChild(h('<div class="group-title">' + icon(meta.icon) + esc(meta.label) +
      '<span class="gt-line"></span><span class="gt-meta">' + onCount + " / " + list.length + " 接入 allbot</span></div>"));
    const grid = h('<div class="mod-list"></div>');
    list.forEach((m) => grid.appendChild(renderModuleRow(m)));
    holder.appendChild(grid);
  });
}

function renderModuleRow(m) {
  const row = h('<div class="mod-row">' +
    '<label class="mod-check"><input type="checkbox"><span class="mc-box"></span></label>' +
    '<div class="mod-main"><div class="mod-name"></div><div class="mod-desc"></div>' +
    '<div class="mod-botid"></div></div>' +
    '<div class="mod-side"></div></div>');
  $(".mod-name", row).textContent = m.name;
  $(".mod-desc", row).textContent = m.description || "";
  $(".mod-botid", row).textContent = m.bot_id;
  const cb = $("input[type=checkbox]", row);
  cb.checked = !!m.enabled;
  cb.addEventListener("change", () => saveModule(m.bot_id, { enabled: cb.checked }));

  const side = $(".mod-side", row);
  if (m.standalone) {
    side.innerHTML = '<span class="tag tag-blue">独立身份</span>' +
      '<button class="btn btn-sm btn-ghost mod-clear">清除 token</button>';
    $(".mod-clear", side).addEventListener("click", () => saveModule(m.bot_id, { own_token: "" }));
  } else if (m.has_own_token) {
    side.innerHTML = '<span class="tag tag-amber">已配 token</span>';
  } else {
    side.innerHTML = '<span class="tag tag-green">接入 allbot</span>' +
      '<button class="btn btn-sm btn-ghost mod-token">独立 token</button>';
    $(".mod-token", side).addEventListener("click", () => promptModuleToken(m));
  }
  if (!m.enabled) row.classList.add("mod-off");
  return row;
}

function promptModuleToken(m) {
  const v = window.prompt(
    "给「" + m.name + "」配置独立 token（可选）\n\n" +
    "填了之后该模块会脱离 allbot，用自己的身份接入——\n" +
    "适合账号密码库这类需要权限隔离的场景。\n\n" +
    "留空则取消。",
    ""
  );
  if (v === null) return;
  const token = v.trim();
  if (!token) return;
  saveModule(m.bot_id, { own_token: token });
}

async function saveModule(botId, patch) {
  try {
    const res = await api("POST", "/api/module/save",
      Object.assign({ bot_id: botId }, patch));
    MODULES.status = res.status || MODULES.status;
    renderModuleStatus();
    await loadModules();
    const m = MODULES.items.find((x) => x.bot_id === botId);
    let msg = "已保存";
    if (m) {
      if (m.standalone) msg += " · 该模块现在用独立身份";
      else if (!m.enabled) msg += " · 已关闭，不参与路由";
      else msg += " · 已接入 allbot";
    }
    toast(msg, "ok");
  } catch (e) { /* 已 toast */ }
}

async function showConfig(focusGroupId) {
  stopQueueTimer();
  STATE.current = { type: "config" };
  setCrumb(["控制台", "设置"]);
  MAIN().classList.remove("no-scroll");
  MAIN().innerHTML = '<div class="main-inner">' +
    pageHead("设置", "全部配置都是大白话表单，保存后自动写入 .env 文件，不需要懂代码",
      '<span id="cfg-dirty" style="display:none" class="dirty-hint"><span class="dirty-dot"></span><span id="cfg-dirty-n"></span></span>' +
      '<button class="btn" id="cfg-restart" title="重新读取 .env 并重启控制台">' + icon("rotate") + "重启服务</button>" +
      '<button class="btn btn-primary" id="cfg-save">' + icon("check") + "保存配置</button>") +
    '<div id="cfg-mode-wrap" style="margin-bottom:12px"></div>' +
    '<div class="settings-layout"><aside class="settings-nav" id="cfg-nav"><div class="sn-label">设置分类</div></aside>' +
    '<div class="settings-content" id="cfg-content">' + skeletonBlock("table") + "</div></div></div>";

  CFG.collapsedGroups = {};
  $("#cfg-save").addEventListener("click", (ev) => withBusy(ev.currentTarget, saveConfig));
  $("#cfg-restart").addEventListener("click", confirmRestart);
  await loadConfigForm(focusGroupId);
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
  const activeId = (focusGroupId && CFG.groups.some((g) => g.id === focusGroupId))
    ? focusGroupId
    : (CFG.groups[0] ? CFG.groups[0].id : null);
  selectGroup(activeId);
  renderModeBanner();
  refreshDirtyUI();
}

function renderModeBanner() {
  const wrap = document.getElementById("cfg-mode-wrap");
  if (!wrap || !CFG.mode) return;
  const ok = CFG.mode.level === "ok";
  wrap.innerHTML = '<div class="mode-banner ' + (ok ? "ok" : "warn") + '" style="margin:0">' +
    icon(ok ? "check-circle" : "alert") + "<span>" + esc(CFG.mode.text) + "</span></div>";
  renderFeishuDiag();
}

/* ------------------------------------------------ 飞书连接诊断 */
/* 飞书后台显示「连接失败」时，最常见的原因有几种：
   凭证错、没开机器人能力、SDK 没装、长连接没起来。
   这里把它们区分开，用户不用再去翻日志猜。 */
async function renderFeishuDiag() {
  const wrap = document.getElementById("cfg-mode-wrap");
  if (!wrap) return;
  let info;
  try {
    info = await api("GET", "/api/feishu/connection");
  } catch (e) { return; }

  const lvl = info.level || "warn";
  const lvlText = lvl === "ok" ? "已连接" : lvl === "error" ? "异常" : "待配置";
  const lvlCls = lvl === "ok" ? "ok" : lvl === "error" ? "err" : "warn";

  // 默认收起成一行摘要，避免诊断信息把设置首页撑满
  const box = h('<div class="fs-diag collapsed">' +
    '<div class="fs-diag-head">' +
    icon(lvl === "ok" ? "check-circle" : lvl === "error" ? "alert" : "info") +
    "<span>飞书连接状态</span>" +
    '<span class="fs-state ' + lvlCls + '">' + lvlText + "</span>" +
    '<span class="spacer"></span>' +
    '<button class="btn btn-sm btn-ghost" id="fs-test">测试连接</button>' +
    '<span class="fs-chev">' + icon("chevron-down") + "</span>" +
    "</div>" +
    '<div class="fs-diag-body">' +
    '<div class="fs-diag-text"></div>' +
    '<div class="fs-diag-rows"></div>' +
    "</div></div>");
  $(".fs-diag-text", box).textContent = info.text || "";

  $(".fs-diag-head", box).addEventListener("click", (ev) => {
    if (ev.target.closest("#fs-test")) return;
    box.classList.toggle("collapsed");
  });

  const rows = [];
  rows.push(["接入方式", info.mode === "openapi" ? "真实接入（openapi）" : "本地模拟"]);
  rows.push(["官方 SDK", info.sdk_available ? "已安装 lark-oapi" : "未安装（pip install lark-oapi）"]);
  rows.push(["App ID", info.app_id_set ? "已填写" : "未填写"]);
  rows.push(["App Secret", info.app_secret_set ? "已填写" : "未填写"]);
  rows.push(["长连接", info.connected ? "已建立" : info.started ? "建立中/重连中" : "未启动"]);
  if (info.bot_name) rows.push(["机器人", info.bot_name]);
  if (info.received || info.sent) rows.push(["收发", "收到 " + info.received + " 条 / 发出 " + info.sent + " 条"]);
  if (info.error) rows.push(["错误", info.error]);

  const table = h('<div class="fs-diag-table"></div>');
  rows.forEach(([k, v]) => {
    const r = h('<div class="fs-row"><span class="fs-k"></span><span class="fs-v"></span></div>');
    $(".fs-k", r).textContent = k;
    $(".fs-v", r).textContent = v;
    table.appendChild(r);
  });
  $(".fs-diag-rows", box).appendChild(table);

  // 多维表格状态（单独一段，因为它出错时需要用户去后台开权限）
  try {
    const bt = await api("GET", "/api/feishu/bitable");
    const sec = h('<div class="fs-sub"><div class="fs-sub-head"></div><div class="fs-sub-body"></div></div>');
    $(".fs-sub-head", sec).textContent = "多维表格";
    const body = $(".fs-sub-body", sec);
    const line = h('<div class="fs-row"><span class="fs-k"></span><span class="fs-v"></span></div>');
    $(".fs-k", line).textContent = bt.engine === "openapi" ? "真实表格" : "本地仿真";
    $(".fs-v", line).textContent = bt.text || "";
    body.appendChild(line);
    (bt.tables || []).forEach((t) => {
      const r = h('<div class="fs-row"><span class="fs-k"></span><span class="fs-v"></span></div>');
      $(".fs-k", r).textContent = t.name;
      const ok = t.ok !== false;
      $(".fs-v", r).textContent = ok
        ? "可访问（" + (t.fields || 0) + " 个字段）"
        : (t.error || "不可访问");
      body.appendChild(r);
    });
    if (bt.apply_url) {
      const a = h('<a class="fs-apply" target="_blank" rel="noopener">去飞书开通多维表格权限 →</a>');
      a.href = bt.apply_url;
      body.appendChild(a);
    }
    $(".fs-diag-body", box).appendChild(sec);
  } catch (e) { /* 忽略 */ }

  $("#fs-test", box).addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    try {
      const res = await api("GET", "/api/feishu/test");
      toast(res.text || "测试完成", res.ok ? "ok" : true);
      if (!res.ok && res.detail) {
        console.log("飞书连接错误详情：", res.detail);
      }
    } catch (e) { /* 已 toast */ }
  }));

  wrap.appendChild(box);
}

function renderConfigNav() {
  const nav = document.getElementById("cfg-nav");
  if (!nav) return;
  nav.innerHTML = '<div class="sn-label">设置分类</div>';
  CFG.groups.forEach((g) => {
    const item = document.createElement("button");
    item.className = "sn-item";
    item.setAttribute("data-g", g.id);
    item.innerHTML = icon(CFG_ICON[g.id] || "settings", "sn-icon") +
      '<span class="sn-text"><span class="sn-title">' + esc(g.title) + "</span>" +
      '<span class="sn-desc">' + g.fields.length + " 项配置</span></span>" +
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
  head.innerHTML = icon(CFG_ICON[g.id] || "settings", "sc-icon") +
    '<div class="sc-titles"><div class="sc-title">' + esc(g.title) + "</div>" +
    '<div class="sc-desc">' + esc(g.desc) + "</div></div>" +
    '<button class="sc-chevron" title="折叠/展开">' + icon("chevron-down") + "</button>";

  const bodyEl = document.createElement("div");
  bodyEl.className = "sc-body" + (collapsed ? " collapsed" : "");
  const chev = head.querySelector(".sc-chevron");
  if (collapsed) chev.style.transform = "rotate(-90deg)";

  head.addEventListener("click", () => {
    CFG.collapsedGroups[g.id] = !CFG.collapsedGroups[g.id];
    const c = CFG.collapsedGroups[g.id];
    bodyEl.classList.toggle("collapsed", c);
    chev.style.transform = c ? "rotate(-90deg)" : "";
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
    advBtn.innerHTML = icon("chevron-right") + "<span>高级设置（不常用参数，默认折叠）</span>";
    const advBlock = document.createElement("div");
    advBlock.className = "adv-block";
    advanced.forEach((f) => advBlock.appendChild(renderConfigField(f)));
    advBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      const open = advBlock.classList.toggle("open");
      advBtn.classList.toggle("open", open);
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
    const eye = h('<button class="pwd-eye" title="显示已保存的密钥" aria-label="显示密钥">' + icon("eye") + "</button>");
    let revealed = false;
    eye.addEventListener("click", async () => {
      if (input.value) {
        if (revealed) {
          input.value = "";
          input.type = "password";
          eye.innerHTML = icon("eye");
          eye.title = "显示已保存的密钥";
          revealed = false;
          return;
        }
        input.type = input.type === "password" ? "text" : "password";
        eye.innerHTML = icon(input.type === "password" ? "eye" : "eye-off");
        return;
      }
      if (!f.is_set) {
        toast("这项还没有保存过内容，直接填写即可", true);
        return;
      }
      eye.disabled = true;
      try {
        const r = await api("GET", "/api/config/reveal?key=" + encodeURIComponent(f.key));
        if (r && r.value) {
          input.value = r.value;
          input.type = "text";
          eye.innerHTML = icon("eye-off");
          eye.title = "隐藏并清空";
          revealed = true;
          toast("已显示已保存的明文，再次点击可收起", "ok");
        } else {
          toast("这项配置当前没有保存内容", true);
        }
      } catch (e) { /* 错误已 toast */ }
      eye.disabled = false;
    });
    wrap.appendChild(input);
    wrap.appendChild(eye);
    if (f.action === "random") {
      const dice = h('<button class="btn btn-sm" style="margin-top:7px">' + icon("dice") + "随机生成一个安全密钥</button>");
      dice.addEventListener("click", () => {
        const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";
        let out = "";
        for (let i = 0; i < 36; i++) out += chars[Math.floor(Math.random() * chars.length)];
        input.type = "text";
        eye.innerHTML = icon("eye-off");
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
        chip.addEventListener("click", () => {
          input.value = p.value;
          CFG.values[f.key] = p.value;
          refreshDirtyUI();
        });
        chips.appendChild(chip);
      });
      ctrl.appendChild(chips);
    }
  }
  return el;
}

async function saveConfig() {
  const allFields = {};
  CFG.groups.forEach((g) => g.fields.forEach((f) => { allFields[f.key] = f; }));
  const values = {};
  Object.keys(CFG.values).forEach((k) => {
    const field = allFields[k];
    const v = CFG.values[k];
    if (field && field.type === "password" && v === "") return;
    values[k] = v;
  });

  let res;
  try {
    res = await api("POST", "/api/config/save", { values });
  } catch (e) { return; }

  if (!res.ok) {
    const slot = document.getElementById("cfg-err-slot");
    if (slot) {
      slot.innerHTML = '<div class="cfg-err-list">保存失败，请修正后再试：<br>· ' +
        (res.errors || []).map((e) => esc(e)).join("<br>· ") + "</div>";
      slot.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    toast("有 " + (res.errors || []).length + " 项配置未通过检查", true);
    return;
  }

  const live = (res.applied_live || []).length;
  const restart = res.need_restart || [];
  let msg = "已保存 " + res.saved.length + " 项配置";
  if (live) msg += "，其中 " + live + " 项已即时生效";
  toast(msg, "ok");
  if (restart.length) {
    const names = restart.map((k) => (allFields[k] && allFields[k].label) || k);
    toast("以下配置需重启才生效：" + names.join("、") + "。点右上「重启服务」即可", true);
    highlightRestartBtn();
  } else {
    toast("全部修改无需重启，已即时生效", "ok");
  }
  const keep = CFG.active;
  await loadConfigForm(keep);
  refreshOverview();
}

/* ---------------------------------------------------------------- 重启服务 */
function highlightRestartBtn() {
  const btn = document.getElementById("cfg-restart");
  if (!btn) return;
  btn.classList.add("btn-attn");
  clearTimeout(STATE._attnTimer);
  STATE._attnTimer = setTimeout(() => btn.classList.remove("btn-attn"), 7000);
}

function confirmRestart() {
  const dirtyGroups = CFG.groups.filter((g) => groupDirty(g.id));
  const mask = modal(
    "<h3>" + icon("rotate") + "重启控制台</h3>" +
    '<div class="modal-text">重启会重新读取 <code>.env</code>，让标记「重启生效」的配置真正起作用。' +
    "<br>期间页面会短暂失联（约 2~3 秒），正在处理的队列任务会被中断。" +
    (dirtyGroups.length
      ? '<div style="margin-top:10px;padding:9px 12px;background:var(--amber-soft);border:1px solid var(--amber-line);border-radius:8px;color:var(--amber)">' +
        "还有 " + dirtyGroups.length + " 个分区有未保存的修改，重启会丢弃，建议先保存。</div>"
      : "") +
    "</div>" +
    '<div class="modal-foot"><button class="btn" id="rs-cancel">取消</button>' +
    '<button class="btn btn-primary" id="rs-ok">立即重启</button></div>'
  );
  $("#rs-cancel", mask).addEventListener("click", () => mask.remove());
  $("#rs-ok", mask).addEventListener("click", (ev) => withBusy(ev.currentTarget, async () => {
    try {
      await api("POST", "/api/system/restart", {});
    } catch (e) { /* 服务断开属正常，靠轮询确认 */ }
    mask.remove();
    waitForRestart();
  }));
}

async function waitForRestart() {
  const overlay = h(
    '<div class="restart-overlay"><div class="restart-box">' +
    '<div class="restart-spin"></div><div id="rs-txt">正在重启控制台…</div>' +
    '<div class="restart-hint">服务恢复后会自动刷新页面</div></div></div>'
  );
  document.body.appendChild(overlay);
  const txt = $("#rs-txt", overlay);
  const oldBoot = STATE.bootId || "";
  const oldGen = STATE.generation || 0;
  const started = Date.now();
  for (let i = 0; i < 80; i++) {
    await new Promise((r) => setTimeout(r, 400));
    try {
      const res = await fetch("/api/ping", { cache: "no-store" });
      if (res.ok) {
        const data = await res.json();
        const changed = data && data.ok &&
          ((data.generation || 0) !== oldGen || (data.boot_id || "") !== oldBoot);
        if (changed) {
          txt.textContent = "重启完成，正在刷新…";
          setTimeout(() => location.reload(), 350);
          return;
        }
      }
    } catch (e) { /* 端口尚未恢复，继续等 */ }
    txt.textContent = "正在重启控制台… " + Math.round((Date.now() - started) / 1000) + "s";
  }
  overlay.remove();
  toast("重启超时，请到终端手动重新运行 python start.py", true);
}

/* ---------------------------------------------------------------- 定时任务 */
async function initSchedulerMenu() {
  const btn = $("#scheduler-btn");
  const menu = $("#scheduler-menu");
  if (!btn || !menu) return;
  btn.addEventListener("click", async (ev) => {
    ev.stopPropagation();
    menu.classList.toggle("open");
    if (!menu.classList.contains("open")) return;
    menu.innerHTML = '<div class="menu-empty">加载中…</div>';
    try {
      const data = await api("GET", "/api/scheduler");
      menu.innerHTML = "";
      const jobs = data.jobs || [];
      if (!jobs.length) {
        menu.innerHTML = '<div class="menu-empty">没有可用的定时任务</div>';
        return;
      }
      jobs.forEach((j) => {
        const item = h('<button class="menu-item"><span><span class="mi-name"></span><span class="sub"></span></span><span class="tag tag-blue">运行</span></button>');
        $(".mi-name", item).textContent = j.id;
        $(".sub", item).textContent = j.desc;
        item.addEventListener("click", (e2) => {
          e2.stopPropagation();
          withBusy(item, async () => {
            try {
              const res = await api("POST", "/api/scheduler/run", { job_id: j.id });
              (res.replies || []).forEach((r) => toast((r.text ? r.text.slice(0, 70) : "已生成卡片")));
              menu.classList.remove("open");
            } catch (e) { /* toast */ }
          });
        });
        menu.appendChild(item);
      });
    } catch (e) {
      menu.innerHTML = '<div class="menu-empty">加载失败，请稍后再试</div>';
    }
  });
  document.addEventListener("click", (ev) => {
    if (!menu.contains(ev.target) && !btn.contains(ev.target)) menu.classList.remove("open");
  });
}

/* ---------------------------------------------------------------- 启动 */
async function init() {
  loadUiPrefs();
  initTheme();
  initSidebar();

  try {
    const data = await api("GET", "/api/bots");
    STATE.bots = data.bots || [];
  } catch (e) {
    MAIN().innerHTML = '<div class="main-inner">' + emptyState("服务暂时不可用", "请确认控制台已启动后刷新页面") + "</div>";
    return;
  }
  try {
    const p = await api("GET", "/api/ping");
    STATE.bootId = p.boot_id || "";
    STATE.generation = p.generation || 0;
  } catch (e) { /* 老版本后端没有 /api/ping */ }

  initSchedulerMenu();
  renderRoute();  // 侧栏首次渲染由路由里的分组同步逻辑触发
  window.addEventListener("hashchange", renderRoute);
}

document.addEventListener("DOMContentLoaded", init);
