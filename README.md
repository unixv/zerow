# ATRIUM — Settlement Command

The new settlement strategy game retains the ATRIUM public name; it does not restore the retired social game. Internal database, cookie, and environment names remain compatible to preserve existing saves and configuration. A lightweight browser settlement strategy prototype for Raspberry Pi Zero W.

Run: install requirements, set FRONTIER_DB to a writable SQLite path and ZEROW_SECURE_COOKIES=0 for local HTTP only, then python app.py. Visit localhost:8000. Production HTTPS cookies default to Secure. The existing systemd deployment and /health endpoint remain compatible. Old game database and Git history are not imported or erased. New saves live at /opt/zerow/data/frontier.sqlite3.

Current playable loop: gather food, harvest wood, explore, build, trade, survive daily events, and reach the settlement objective. Browser cookie identifies an anonymous isolated save; no legacy accounts. World events can use the production LakeShark Question API; unavailable or rejected responses use explicitly labeled local events. The inspector displays only returned run IDs, sources, latency and token counts. Live device execution requires verification.

## LakeShark showcase release gates

1. Verify current official LakeShark authentication, published execution API, input/output schemas, limits and error handling. Do not invent URLs or response fields.
2. Create versioned workflows for world events, faction decisions and quests. Route game state through bounded structured schemas and validate all returned proposed effects against game rules. Keep resources, state mutations and authorization server authoritative.
3. Demonstrate deterministic reuse with measured repeat executions, fresh outcomes when context changes, policy/validation failure handling, and observable real execution IDs, versions, latency and reuse indicators only where actually returned. Clearly label any fallback; never simulate LakeShark telemetry.
4. Keep credentials server-side in environment or deployment secret storage, never public repository/browser. Require bounded timeout, concurrency, rate limits, retry/idempotency policy and cost control for the public demo.
5. Add interactive developer inspector, architecture documentation, actual execution evidence and a reproducible end-to-end smoke test. Product showcase is not complete until a real published LakeShark execution affects the game safely.

## Verification

python -m unittest discover -s tests -v

GitHub Actions runs unit and Chromium playtests; inspect exact-head checks and 1280/390/320 screenshots before merging. Public Pi deployment is not proven by CI alone.

## Live world events on Pi
The existing systemd drop-in can load /etc/zerow/lakeshark.env (root-owned, mode 0600). Use LAKESHARK_API_URL=https://lakeshark.dev/api/answers/v1/questions and LAKESHARK_EVENTS_KEY. No keys in Git or browser. Optional FRONTIER_AI_DAILY_LIMIT defaults to 60 attempts per UTC day (0 disables requests; hard ceiling 500). A persisted global budget, three-second pacing, one in-flight request, bounded socket timeout, no automatic retries, no redirects, and bounded response length protect the device and provider. Any invalid event or upstream failure falls back locally. The game accepts only the exact five event fields and integer resource effects between -5 and 5; LakeShark never writes game state. Network requests occur outside the SQLite write transaction, with optimistic state checks before commit. Other AnswerSets are not connected in this release. Run the unit suite and browser playtest before merge. On the Pi, check systemctl status zerow and issue a game order; confirm the inspector shows an actual run ID, and compare it with LakeShark execution history. Do not interpret local fallback as provider reuse.

# World-event reliability and existing Pi installations

The Flask settlement game runs as `zerow.service` from `/opt/zerow/app.py`.
The `unixv/atrium` release updater targets a different backend/frontend application;
changing its service name will not update this game.

After pulling a tested release of this repository into the existing checkout, run:

```bash
sudo bash /opt/zerow/deploy/repair-live-install.sh
```

This installs the correct Zero W update timer and preserves the existing game
service, environment, database and save cookies. It disables the unrelated Atrium
timer only when that application's service is absent. Updates test the proposed
checkout before deployment, preserve locally modified tracked files, and roll
back after a failed restart/health check.

World-event requests allow 90 seconds for generation and learning review.
`FRONTIER_AI_TIMEOUT_SECONDS` optionally sets a timeout between 15 and 95 seconds.
The request is never automatically retried after an uncertain outcome. A timeout,
HTTP failure, contract failure or invalid event applies a bounded local event and
records a distinct safe reason, request ID and elapsed time. Credentials, prompts,
raw provider responses and exception messages are never logged or displayed.
Live responses preserve learning status, provider-call count and scoring version.

Event contract: `answer_type` is `json`, `actions` is an empty array, and
`answer_value` contains exactly `name` (1–80 characters), `description` (1–280),
integer `food` and `wood` changes in −5…5, and severity `low`, `medium` or `high`.
The game validates this contract before applying any effect. Fallback events avoid
the previous two event names. Order previews include food consumption; actual
order, consumption, event and population changes remain in the saved turn result.
