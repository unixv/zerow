# FRONTIER — Settlement Command

Clean replacement of the retired social game. A lightweight browser settlement strategy prototype for Raspberry Pi Zero W.

Run: install requirements, set FRONTIER_DB to a writable SQLite path and ZEROW_SECURE_COOKIES=0 for local HTTP only, then python app.py. Visit localhost:8000. Production HTTPS cookies default to Secure. The existing systemd deployment and /health endpoint remain compatible. Old game database and Git history are not imported or erased. New saves live at /opt/zerow/data/frontier.sqlite3.

Current playable loop: gather food, harvest wood, explore, build, trade, survive daily events, and reach the settlement objective. Browser cookie identifies an anonymous isolated save; no legacy accounts. This is an explicitly local simulation, not a live AI integration.

## LakeShark showcase release gates

1. Verify current official LakeShark authentication, published execution API, input/output schemas, limits and error handling. Do not invent URLs or response fields.
2. Create versioned workflows for world events, faction decisions and quests. Route game state through bounded structured schemas and validate all returned proposed effects against game rules. Keep resources, state mutations and authorization server authoritative.
3. Demonstrate deterministic reuse with measured repeat executions, fresh outcomes when context changes, policy/validation failure handling, and observable real execution IDs, versions, latency and reuse indicators only where actually returned. Clearly label any fallback; never simulate LakeShark telemetry.
4. Keep credentials server-side in environment or deployment secret storage, never public repository/browser. Require bounded timeout, concurrency, rate limits, retry/idempotency policy and cost control for the public demo.
5. Add interactive developer inspector, architecture documentation, actual execution evidence and a reproducible end-to-end smoke test. Product showcase is not complete until a real published LakeShark execution affects the game safely.

## Verification

python -m unittest discover -s tests -v

GitHub Actions runs unit and Chromium playtests; inspect exact-head checks and 1280/390/320 screenshots before merging. Public Pi deployment is not proven by CI alone.
