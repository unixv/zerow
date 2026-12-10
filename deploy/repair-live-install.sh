#!/usr/bin/env bash
# Repair the updater for the existing /opt/zerow game; preserve its service/env.
set -euo pipefail
if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run with sudo: sudo bash /opt/zerow/deploy/repair-live-install.sh" >&2
  exit 1
fi
APP=/opt/zerow
test -d "$APP/.git"
systemctl cat zerow.service >/dev/null
exec_start=$(systemctl show zerow.service -p ExecStart --value)
if [[ "$exec_start" != *"/opt/zerow/app.py"* ]]; then
  echo "zerow.service does not run /opt/zerow/app.py; refusing to change its deployment." >&2
  exit 1
fi
install -m 644 "$APP/deploy/zerow-update.service" /etc/systemd/system/zerow-update.service
install -m 644 "$APP/deploy/zerow-update.timer" /etc/systemd/system/zerow-update.timer
systemctl daemon-reload
systemctl enable --now zerow-update.timer
systemctl start zerow-update.service
# Disable the unrelated updater only when its target app is absent and the
# installed script matches the separate unixv/atrium application.
if ! systemctl cat atrium.service >/dev/null 2>&1 \
  && [[ -f /usr/local/sbin/atrium-update ]] \
  && grep -qF 'REPO="unixv/atrium"' /usr/local/sbin/atrium-update; then
  systemctl disable --now atrium-update.timer 2>/dev/null || true
  systemctl reset-failed atrium-update.service 2>/dev/null || true
fi
systemctl restart zerow.service
for attempt in 1 2 3 4 5; do
  if curl -fsS --max-time 3 http://127.0.0.1:8000/health; then
    echo
    echo "Existing Zero W game and updater are ready. Service credentials were preserved."
    exit 0
  fi
  sleep 2
done
echo "Game health check failed; inspect journalctl -u zerow.service." >&2
exit 1
