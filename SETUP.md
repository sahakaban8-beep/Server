# Server Bridge — Ubuntu + ZeroTier Setup

## Architecture

```
Your PC (Windows)  ←→  ZeroTier  ←→  Ubuntu Server
     │                                   │
     ├── Telegram → Bot                  ├── bridge.service (systemd)
     ├── Git push → GitHub               ├── opencode CLI
     ├── SCP via ZeroTier                ├── Python/Node.js projects
     └── SSH: ssh srv@10.147.1.2         └── /home/srv/projects/
```

## Step 1: ZeroTier Network

1. **Install ZeroTier on your PC**: https://www.zerotier.com/download/
2. **Create network**: https://my.zerotier.com → Create Network → copy **Network ID**
3. **Join from your PC**: ZeroTier tray icon → Join Network → paste ID

## Step 2: Install Ubuntu Server

Install Ubuntu 24.04 LTS Server with:
- Username: `srv`
- Check "Install OpenSSH server"

## Step 3: ZeroTier on Server

```bash
curl -s https://install.zerotier.com | sudo bash
sudo zerotier-cli join YOUR_NETWORK_ID
sudo zerotier-cli info   # copy Device ID
```

Back on my.zerotier.com → authorize both devices. Note their IPs (e.g. 10.147.1.x).

Test connectivity:
```bash
ping 10.147.1.2    # from your PC to server
ssh srv@10.147.1.2 # SSH via ZeroTier
```

## Step 4: Copy Bridge Files

```bash
# From your PC (in the Server folder):
scp -r . srv@10.147.1.2:/home/srv/bridge/
```

## Step 5: Run Setup on Server

```bash
ssh srv@10.147.1.2
sudo bash /home/srv/bridge/setup-ubuntu.sh
```

## Step 6: Configure Bridge

```bash
nano /home/srv/bridge/.env
```

Fill in:
- `BRIDGE_BOT_TOKEN` — from @BotFather
- `BRIDGE_ADMIN_ID` — your Telegram ID (from @userinfobot)
- `OPENROUTER_API_KEY` — from https://openrouter.ai/keys (recommended)

Optional:
- `OPENCODE_API_KEY` — from https://opencode.ai/zen (alternative to OpenRouter)
- `OPENCODE_MODEL` — model ID (default: `deepseek/deepseek-v4-flash`)
- `FALLBACK_MODEL` — fallback if primary fails (default: `openai/gpt-4o-mini`)

## Step 7: Start Bridge

```bash
sudo systemctl enable --now bridge.service
sudo systemctl status bridge.service
```

## Step 8: Check Logs

```bash
journalctl -u bridge.service -f
```

## Step 9: Send Messages

Write to your bot in Telegram:
- `/start` — help
- `/workspace` — show project folder
- `show files in workspace`
- `clone https://github.com/username/repo.git`

## Useful Commands

```bash
# Bridge logs
journalctl -u bridge.service -n 50

# Restart bridge
sudo systemctl restart bridge.service

# ZeroTier status
sudo zerotier-cli listnetworks

# Update bridge (from your PC)
# After editing files locally:
scp -r /path/to/server/bridge/* srv@10.147.1.2:/home/srv/bridge/
ssh srv@10.147.1.2 "sudo systemctl restart bridge.service"
```

## Updating from Local PC

Use the update script:
```bash
bash update-bridge.sh ./bridge
```

Or use the agent in Telegram:
```
update bridge from GitHub
```
