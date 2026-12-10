#!/usr/bin/env bash
# Run by systemd as root. The repository is public; no inbound SSH or GitHub secrets needed.
set -euo pipefail
APP=/opt/zerow
USER_NAME=$(stat -c '%U' "$APP")
STATE_DIR=/var/lib/zerow-deploy
mkdir -p "$STATE_DIR"
exec 9>"$STATE_DIR/lock"
flock -n 9 || exit 0

# Git and pip always run as the unprivileged app owner.
as_user() { runuser -u "$USER_NAME" -- "$@"; }

cleanup_unmatched_updater() {
  # Only retire the separate app's timer when its target is absent and this
  # game's own update timer is already enabled. Keep installed Atrium apps alone.
  if systemctl is-enabled --quiet zerow-update.timer \
    && ! systemctl cat atrium.service >/dev/null 2>&1 \
    && [[ -f /usr/local/sbin/atrium-update ]] \
    && grep -qF 'REPO="unixv/atrium"' /usr/local/sbin/atrium-update \
    && systemctl is-enabled --quiet atrium-update.timer; then
    systemctl disable --now atrium-update.timer
    systemctl reset-failed atrium-update.service 2>/dev/null || true
    echo "Disabled unmatched Atrium updater; the enabled Zero W timer owns this game."
  fi
}

as_user git -C "$APP" fetch --quiet origin main
latest=$(as_user git -C "$APP" rev-parse refs/remotes/origin/main)
previous=$(as_user git -C "$APP" rev-parse HEAD)

if [[ "$latest" == "$previous" ]] && systemctl is-active --quiet zerow.service; then
  cleanup_unmatched_updater
  exit 0
fi

# Preserve local tracked modifications instead of silently erasing them.
if ! as_user git -C "$APP" diff-index --quiet HEAD --; then
  echo "Tracked files have local changes; deployment stopped without replacing them." >&2
  exit 1
fi

# Test the proposed checkout before touching the live files or spending AI budget.
stage=$(mktemp -d /tmp/zerow-check.XXXXXXXX)
trap 'rm -rf "$stage"' EXIT
chmod 755 "$stage"
as_user git -C "$APP" archive "$latest" | tar -x -C "$stage"
as_user env LAKESHARK_EVENTS_KEY= LAKESHARK_API_URL= PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$stage" "$APP/.venv/bin/python" -m unittest discover -s "$stage/tests" -v

echo "Deploying Zero W: $previous -> $latest"
as_user git -C "$APP" reset --hard "$latest"

if ! as_user "$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.txt"; then
  echo "Dependency installation failed; rolling back" >&2
  as_user git -C "$APP" reset --hard "$previous"
  as_user "$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.txt" || true
  exit 1
fi

systemctl restart zerow.service || true
healthy=false
for _ in 1 2 3 4 5; do
  if systemctl is-active --quiet zerow.service && curl --fail --silent --max-time 3 -o /dev/null http://127.0.0.1:8000/health; then
    healthy=true
    break
  fi
  sleep 2
done

if [[ "$healthy" == true ]]; then
  cleanup_unmatched_updater
  echo "Deployed $latest successfully"
  exit 0
fi

echo "Health check failed; rolling back to $previous" >&2
as_user git -C "$APP" reset --hard "$previous"
as_user "$APP/.venv/bin/python" -m pip install -q -r "$APP/requirements.txt" || true
systemctl restart zerow.service || true
exit 1
