#!/bin/bash
set -euo pipefail

# ============================================================
# Ubuntu Server Setup Script for Telegram Bridge
# Run this as root on a fresh Ubuntu 24.04 server
# ============================================================

BOLD='\033[1m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log()  { echo -e "${GREEN}[✓]${NC} $1"; }
warn() { echo -e "${YELLOW}[!]${NC} $1"; }

# --- Config ---
USER="srv"
WORKSPACE="/home/${USER}/projects"
BRIDGE_DIR="/home/${USER}/bridge"

if [ "$EUID" -ne 0 ]; then
    echo "Run as root: sudo bash setup-ubuntu.sh"
    exit 1
fi

echo ""
echo "====================================="
echo "  Server Setup for Telegram Bridge"
echo "====================================="
echo ""

# --- 1. System packages ---
log "Updating system packages..."
apt update && apt upgrade -y

log "Installing required packages..."
apt install -y \
    curl wget git \
    python3 python3-pip python3-venv \
    nodejs npm \
    ufw htop screen

# --- 2. Python dependencies ---
log "Installing Python dependencies..."
pip3 install aiogram>=3.20

# --- 3. OpenCode (latest) ---
if ! command -v opencode &>/dev/null; then
    log "Installing OpenCode..."
    curl -fsSL https://opencode.ai/install | bash
    # Add to PATH for root and user
    echo 'export PATH="$HOME/.opencode:$PATH"' >> /root/.bashrc
    echo 'export PATH="$HOME/.opencode:$PATH"' >> /home/${USER}/.bashrc
else
    log "OpenCode already installed: $(opencode --version)"
fi

# --- 4. OpenCode config ---
log "Creating OpenCode config..."
mkdir -p /home/${USER}/.opencode/skills/server-manager

cat > /home/${USER}/.opencode/opencode.json << 'EOF'
{
  "$schema": "https://opencode.ai/config.json",
  "model": "deepseek/deepseek-v4-flash",
  "provider": {
    "openrouter": {
      "options": {
        "apiKey": "{env:OPENROUTER_API_KEY}"
      },
      "models": {
        "deepseek/deepseek-v4-flash": {
          "interleaved": {
            "field": "reasoning_content"
          }
        },
        "deepseek/deepseek-v4-pro": {
          "interleaved": {
            "field": "reasoning_content"
          }
        }
      }
    }
  }
}
EOF

cat > /home/${USER}/.opencode/skills/server-manager/SKILL.md << 'SKILLEOF'
---
name: server-manager
description: Manage Ubuntu server projects, processes, and files via shell
---

You are a server management agent on an Ubuntu Linux server.

## Your tools
- Read, write, edit, list files
- Run bash commands
- Use systemctl to manage services
- Use git for version control

## Workspace
/home/srv/projects/

## Rules
1. Always verify paths exist before operating
2. For Python: pip install -r requirements.txt
3. For Node.js: npm install
4. Use tmux or systemd for persistent processes
5. Report results clearly
6. For dangerous operations, ask for confirmation first
SKILLEOF

chown -R ${USER}:${USER} /home/${USER}/.opencode

# --- 5. Create workspace ---
log "Creating workspace..."
mkdir -p ${WORKSPACE}
chown -R ${USER}:${USER} ${WORKSPACE}

# --- 6. Bridge setup ---
log "Setting up bridge directory..."
mkdir -p ${BRIDGE_DIR}
cat > /etc/systemd/system/bridge.service << 'SERVICEEOF'
[Unit]
Description=Telegram Bridge for Server Management
After=network.target zerotier-one.service
Wants=zerotier-one.service

[Service]
Type=simple
User=srv
Group=srv
WorkingDirectory=/home/srv/bridge
EnvironmentFile=/home/srv/bridge/.env
ExecStart=/usr/bin/python3 /home/srv/bridge/bridge.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
SERVICEEOF

systemctl daemon-reload

# --- 7. Firewall ---
log "Configuring firewall..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow ssh
ufw --force enable

# --- 8. Summary ---
echo ""
echo "====================================="
log "Setup complete!"
echo ""
echo "  Next steps:"
echo "  1. Copy bridge files to ${BRIDGE_DIR}:"
echo "     scp -r Server/* srv@SERVER_IP:${BRIDGE_DIR}/"
echo ""
echo "  2. Edit .env:"
echo "     nano ${BRIDGE_DIR}/.env"
echo ""
echo "  3. Start the bridge:"
echo "     systemctl enable --now bridge.service"
echo "     systemctl status bridge.service"
echo ""
echo "  4. Check logs:"
echo "     journalctl -u bridge.service -f"
echo "====================================="
