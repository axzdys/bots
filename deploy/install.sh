#!/usr/bin/env bash
# 统一机器人套件 · 一键部署到 Linux 服务器（Debian / Ubuntu）
#
# 在仓库根目录执行：
#   sudo bash deploy/install.sh
#
# 可选环境变量：
#   INSTALL_DIR=/opt/botsuite   部署目录
#   SERVICE_USER=botsuite       运行用户
#   WEB_CONSOLE_PORT=8765       监听端口
#
# 脚本只负责：系统依赖 → 用户 → 代码 → venv → .env → systemd 服务。
# 反向代理 / HTTPS / 定时任务 / 防火墙属于「按域名定制」的步骤，脚本结束时会打印清单。
set -euo pipefail

INSTALL_DIR="${INSTALL_DIR:-/opt/botsuite}"
SERVICE_USER="${SERVICE_USER:-botsuite}"
PORT="${WEB_CONSOLE_PORT:-8765}"

c_ok()  { printf '\033[32m%s\033[0m\n' "$*"; }
c_warn(){ printf '\033[33m%s\033[0m\n' "$*"; }
c_err() { printf '\033[31m%s\033[0m\n' "$*" >&2; }

# ---------------------------------------------------------------- 前置检查
[ "$(id -u)" -eq 0 ] || { c_err "请用 sudo 运行：sudo bash deploy/install.sh"; exit 1; }
command -v apt-get >/dev/null || { c_err "本脚本仅支持 Debian/Ubuntu；其他系统请按 README 第 10 节手动部署"; exit 1; }

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$SRC/start.py" ] || { c_err "请在仓库根目录运行（找不到 start.py）"; exit 1; }

echo "源代码目录 : $SRC"
echo "部署到     : $INSTALL_DIR"
echo "运行用户   : $SERVICE_USER"
echo "监听端口   : $PORT（仅回环，外部经反向代理访问）"
echo

# ---------------------------------------------------------------- 1 系统依赖
echo "[1/7] 安装系统依赖…"
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip rsync curl apache2-utils nginx >/dev/null
c_ok "     完成"

# ---------------------------------------------------------------- 2 Python 版本
echo "[2/7] 检查 Python 版本与 SQLite FTS5…"
python3 - <<'PY' || { c_err "需要 Python 3.10+"; exit 1; }
import sys
if sys.version_info < (3, 10):
    sys.exit(1)
PY
python3 - <<'PY' || c_warn "     警告：当前 SQLite 未启用 FTS5，中文全文检索会退化为 LIKE 兜底"
import sqlite3, sys
opts = [r[0] for r in sqlite3.connect(":memory:").execute("pragma compile_options")]
sys.exit(0 if any("FTS5" in o.upper() for o in opts) else 1)
PY
c_ok "     完成（$(python3 -V 2>&1)）"

# ---------------------------------------------------------------- 3 运行用户
echo "[3/7] 创建运行用户 $SERVICE_USER…"
if id -u "$SERVICE_USER" >/dev/null 2>&1; then
  c_ok "     已存在，跳过"
else
  useradd --system --create-home --shell /usr/sbin/nologin "$SERVICE_USER"
  c_ok "     已创建"
fi

# ---------------------------------------------------------------- 4 同步代码
echo "[4/7] 同步代码到 $INSTALL_DIR…"
mkdir -p "$INSTALL_DIR"
rsync -a --delete \
  --exclude '.git/' --exclude '.runtime/' --exclude '.probe/' --exclude '.workbuddy/' \
  --exclude '.venv/' --exclude 'data/' --exclude '__pycache__/' --exclude '*.pyc' \
  --exclude '.env' \
  "$SRC"/ "$INSTALL_DIR"/
c_ok "     完成"

# ---------------------------------------------------------------- 5 虚拟环境
echo "[5/7] 创建虚拟环境并安装依赖…"
[ -d "$INSTALL_DIR/.venv" ] || python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install -q --upgrade pip
if [ -f "$INSTALL_DIR/requirements.txt" ]; then
  "$INSTALL_DIR/.venv/bin/pip" install -q -r "$INSTALL_DIR/requirements.txt"
  c_ok "     已安装 requirements.txt（含 lark-oapi，飞书真实通道必需）"
else
  c_ok "     跳过（无 requirements.txt）"
fi

# ---------------------------------------------------------------- 6 配置
echo "[6/7] 初始化 .env 与数据目录…"
mkdir -p "$INSTALL_DIR/data" /var/log/botsuite
if [ ! -f "$INSTALL_DIR/.env" ]; then
  cp "$INSTALL_DIR/.env.example" "$INSTALL_DIR/.env"
  MASTER_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|^ENCRYPTION_MASTER_KEY=.*|ENCRYPTION_MASTER_KEY=${MASTER_KEY}|" "$INSTALL_DIR/.env"
  sed -i "s|^WEB_CONSOLE_HOST=.*|WEB_CONSOLE_HOST=127.0.0.1|" "$INSTALL_DIR/.env"
  sed -i "s|^WEB_CONSOLE_PORT=.*|WEB_CONSOLE_PORT=${PORT}|" "$INSTALL_DIR/.env"
  c_ok "     已生成 .env（随机主密钥 + 仅回环监听）"
  c_warn "     ⚠ 平台凭证（飞书 App ID/Secret、TG Token 等）请在控制台「设置」里填，或手动编辑 .env"
else
  c_warn "     .env 已存在，保持原样（不覆盖已有凭证）"
fi
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR" /var/log/botsuite
chmod 600 "$INSTALL_DIR/.env"
chmod +x "$INSTALL_DIR/deploy/run-job.sh" 2>/dev/null || true

# ---------------------------------------------------------------- 7 systemd
echo "[7/7] 安装并启动 systemd 服务…"
sed -e "s|/opt/botsuite|$INSTALL_DIR|g" \
    -e "s|^User=botsuite$|User=$SERVICE_USER|" \
    -e "s|^Group=botsuite$|Group=$SERVICE_USER|" \
    "$INSTALL_DIR/deploy/botsuite.service" > /etc/systemd/system/botsuite.service
systemctl daemon-reload
systemctl enable --now botsuite >/dev/null 2>&1
sleep 3
if systemctl is-active --quiet botsuite; then
  c_ok "     服务已启动"
else
  c_err "     服务启动失败，查看：journalctl -u botsuite -n 60 --no-pager"
fi

echo
echo "=============== 健康检查 ==============="
if curl -fsS -o /dev/null --max-time 5 "http://127.0.0.1:${PORT}/"; then
  c_ok "HTTP 200，控制台已在 127.0.0.1:${PORT} 运行"
else
  c_warn "端口暂未响应，稍等几秒再试：journalctl -u botsuite -f"
fi
echo
echo "=============== 还需手动完成 ==============="
cat <<EOF
1) 反向代理（对外访问 + 密码保护）
   sudo cp $INSTALL_DIR/deploy/nginx-botsuite.conf /etc/nginx/sites-available/botsuite
   sudo sed -i 's/__DOMAIN__/你的域名/g' /etc/nginx/sites-available/botsuite
   sudo htpasswd -c /etc/nginx/.htpasswd admin
   sudo ln -sf /etc/nginx/sites-available/botsuite /etc/nginx/sites-enabled/botsuite
   sudo nginx -t && sudo systemctl reload nginx

2) HTTPS（强烈建议）
   sudo apt install -y certbot python3-certbot-nginx
   sudo certbot --nginx -d 你的域名

3) 定时任务（17 个早晚简报/巡检/提醒，必须配，否则不会自动跑）
   sudo crontab -u $SERVICE_USER $INSTALL_DIR/deploy/crontab.example
   sudo crontab -u $SERVICE_USER -l

4) 防火墙（只放行 80/443，8765 不对公网开放）
   sudo ufw allow 80,443/tcp && sudo ufw enable

5) 平台凭证
   浏览器打开控制台 → 设置 → 分别填飞书 / Telegram / 微信 的凭证并保存
   保存后点「重启服务」生效（长连接会重连）

常用命令：
   sudo systemctl status botsuite
   sudo systemctl restart botsuite
   sudo journalctl -u botsuite -f
   tail -f /var/log/botsuite/console.log
EOF
