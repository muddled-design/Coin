#!/usr/bin/env bash
# Pulls the repo and restarts coin-scheduler + coin-dashboard ONLY if the
# pull actually moved HEAD — mirrors Atlantis's own
# infrastructure/dashboard/deploy/atlantis-pull-and-restart.sh, including
# the function-wrapping trick: this file rewrites itself mid-run via
# `git pull`, and bash needs the whole body parsed into memory before that
# happens or a trailing line can be silently dropped.
set -euo pipefail

main() {
  cd /opt/coin/repo
  BEFORE="$(git rev-parse HEAD)"
  git pull --ff-only origin main
  AFTER="$(git rev-parse HEAD)"
  chown -R coin:coin /opt/coin/repo

  if [ "$BEFORE" != "$AFTER" ]; then
    echo "HEAD $BEFORE -> $AFTER: restarting coin-scheduler + coin-dashboard"
    /opt/coin/repo/.venv/bin/pip install -q -r /opt/coin/repo/requirements.txt
    systemctl restart coin-scheduler.service coin-dashboard.service
  else
    echo "HEAD unchanged ($BEFORE)"
  fi

  touch /opt/coin/.pull-heartbeat
  chown coin:coin /opt/coin/.pull-heartbeat
}

main "$@"
