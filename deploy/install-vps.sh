#!/usr/bin/env bash
# Coin — VPS installer (Ubuntu; run as root on vmi3354444 / 13.140.144.195).
# Idempotent: safe to re-run. Modeled directly on Atlantis's own
# infrastructure/dashboard/deploy/install-vps.sh.
#
#   bash install-vps.sh 'https://<PAT>@github.com/muddled-design/Coin.git'
#
# What this script does NOT do (deliberately manual, see deploy/README.md):
#   - Copy config.yaml / profile.yaml (real secrets — scp'd once, out of band)
#   - Run `claude login` (interactive OAuth tied to Mr. Wick's subscription —
#     only he can complete it; this script installs the CLI binary only)
set -euo pipefail

REPO_URL="${1:?usage: install-vps.sh <authenticated-repo-url>}"

id -u coin &>/dev/null || useradd --system --create-home --shell /usr/sbin/nologin coin

mkdir -p /opt/coin
if [ -d /opt/coin/repo/.git ]; then
  git -C /opt/coin/repo remote set-url origin "$REPO_URL"
  sudo -u coin git -C /opt/coin/repo pull --ff-only origin main || true
else
  git clone --depth 20 "$REPO_URL" /opt/coin/repo
  chown -R coin:coin /opt/coin/repo
fi
chown coin:coin /opt/coin
chmod 700 /opt/coin

# atlantis-unit-failed@.service (already installed for the main Atlantis
# dashboard) is a generic per-unit failure pager — Coin's units reference it
# via OnFailure= without needing their own copy.
git config --system --get-all safe.directory 2>/dev/null | grep -qx /opt/coin/repo \
  || git config --system --add safe.directory /opt/coin/repo

# ── Python venv + deps ──────────────────────────────────────────────────────
if [ ! -d /opt/coin/repo/.venv ]; then
  sudo -u coin python3 -m venv /opt/coin/repo/.venv
fi
sudo -u coin /opt/coin/repo/.venv/bin/pip install -q --upgrade pip
sudo -u coin /opt/coin/repo/.venv/bin/pip install -q -r /opt/coin/repo/requirements.txt

# ── claude CLI (binary only — login is a separate manual step, see above) ──
if ! command -v claude &>/dev/null; then
  npm install -g @anthropic-ai/claude-code
fi

mkdir -p /opt/coin/repo/storage
chown -R coin:coin /opt/coin/repo/storage

D=/opt/coin/repo/deploy
cp "$D/coin-scheduler.service" "$D/coin-dashboard.service" "$D/coin-pull.service" "$D/coin-pull.timer" /etc/systemd/system/
chmod +x "$D/coin-pull-and-restart.sh"

systemctl daemon-reload
systemctl enable --now coin-scheduler.service coin-dashboard.service coin-pull.timer

cat <<'EOF'

Coin services installed. Two manual steps remain before it's fully live:

  1. Copy config.yaml + profile.yaml (real secrets, never committed) to the
     box, then restart:
       scp config.yaml profile.yaml root@13.140.144.195:/opt/coin/repo/
       ssh root@13.140.144.195 'chown coin:coin /opt/coin/repo/{config,profile}.yaml && \
         chmod 600 /opt/coin/repo/{config,profile}.yaml && \
         systemctl restart coin-scheduler coin-dashboard'

  2. Log the `coin` user into the Claude subscription (interactive OAuth —
     only Mr. Wick can do this, it's tied to his account):
       ssh root@13.140.144.195
       sudo -u coin -H claude login

Dashboard is up on loopback :8502 once config.yaml is in place. Expose it
the same way the main Atlantis dashboard already is:

  A) Tailscale Serve:  tailscale serve --bg 8502
  B) SSH tunnel:        ssh -N -L 8502:localhost:8502 root@13.140.144.195
                         then open http://localhost:8502
EOF
