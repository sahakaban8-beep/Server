#!/bin/bash
# ============================================================
# Run this on YOUR PC after updating bridge files
# It copies the updated files to the server via ZeroTier SSH
# ============================================================

set -euo pipefail

# --- CONFIG ---
SERVER_USER="srv"
SERVER_HOST="10.147.1.2"   # ZeroTier IP of your server
SERVER_PORT="22"
SERVER_BRIDGE_DIR="/home/${SERVER_USER}/bridge"

if [ "$#" -lt 1 ]; then
    echo "Usage: bash update-bridge.sh <local_bridge_dir>"
    echo ""
    echo "Example:"
    echo "  bash update-bridge.sh ./bridge"
    exit 1
fi

LOCAL_DIR="$1"

if [ ! -d "$LOCAL_DIR" ]; then
    echo "Error: Directory '$LOCAL_DIR' not found"
    exit 1
fi

echo "Copying bridge files to ${SERVER_USER}@${SERVER_HOST}:${SERVER_BRIDGE_DIR}/..."
scp -P ${SERVER_PORT} -r "${LOCAL_DIR}"/* "${SERVER_USER}@${SERVER_HOST}:${SERVER_BRIDGE_DIR}/"

echo "Restarting bridge service..."
ssh -p ${SERVER_PORT} "${SERVER_USER}@${SERVER_HOST}" "sudo systemctl restart bridge.service"

echo "Done! Checking status..."
ssh -p ${SERVER_PORT} "${SERVER_USER}@${SERVER_HOST}" "sudo systemctl status bridge.service --no-pager -l | head -10"
