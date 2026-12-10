"""Small, fail-closed LakeShark adapter; never exposes credentials or raw errors."""
import datetime
import json
import logging
import os
import socket
import threading
import time
import urllib.request
import urllib.error
import uuid

API = "https://lakeshark.dev/api/answers/v1/questions"
LOCK = threading.Lock()
MAX_RESPONSE = 32768
LOGGER = logging.getLogger("atrium.lakeshark")
SAFE_UPSTREAM_CODES = frozenset({
    "provider_response_invalid", "provider_timed_out", "provider_unreachable",
    "provider_auth_failed", "provider_rate_limited", "provider_request_rejected",
    "provider_endpoint_or_model_not_found", "provider_upstream_unavailable",
    "provider_generation_failed", "provider_output_contract_failed",
    "provider_egress_blocked",
    "quota_exceeded", "quota_unavailable",
})


class InvalidResponse(ValueError):
    """An allowlisted diagnostic, never raw provider text."""


def request_timeout():
    # Provider generation plus learning review can take longer than 12 seconds.
    try:
        value = float(os.environ.get("FRONTIER_AI_TIMEOUT_SECONDS", "90"))
        if 15 <= value <= 95:
            return value
    except ValueError:
        pass
    return 90.0


def failure(code, started, request_id, **details):
    evidence = {"mode": "local", "reason": code,
                "elapsed_ms": round((time.monotonic() - started) * 1000),
                "request_id": request_id, **details}
    LOGGER.warning("world_event_failed reason=%s request_id=%s elapsed_ms=%s http_status=%s upstream_code=%s",
                   code, request_id, evidence["elapsed_ms"],
                   details.get("http_status", "none"), details.get("upstream_code", "none"))
    return None, evidence


def upstream_code(error):
    # Inspect only bounded JSON and expose only exact known codes.
    try:
        header = error.headers.get("X-LakeShark-Provider-Error") if error.headers else None
        if isinstance(header, str) and header in SAFE_UPSTREAM_CODES:
            return header
        body = json.loads(error.read(MAX_RESPONSE + 1))
        detail = body.get("detail") if isinstance(body, dict) else None
        code = detail.get("code") if isinstance(detail, dict) else detail
        if isinstance(code, str) and code in SAFE_UPSTREAM_CODES:
            return code
    except (ValueError, OSError, TypeError):
        pass
    return None


def response_evidence(body):
    try:
        run_id = str(uuid.UUID(body["run_id"]))
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        raise InvalidResponse("invalid_run_id") from exc
    source = body.get("source")
    if not isinstance(source, str) or not 1 <= len(source) <= 40 or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for c in source):
        raise InvalidResponse("invalid_source")
    evidence = {"mode": "lakeshark", "run_id": run_id, "source": source}
    for field in ("latency_ms", "input_tokens", "output_tokens", "provider_calls"):
        value = body.get(field)
        if type(value) is int and 0 <= value <= 10000000:
            evidence[field] = value
    version = body.get("scoring_version")
    if type(version) is int or (isinstance(version, str) and version.isdigit() and len(version) <= 12):
        evidence["scoring_version"] = version
    learning = body.get("learning")
    if isinstance(learning, dict):
        safe = {}
        if learning.get("status") in {"approved", "pending", "failed", "skipped", "disabled", "reused", "not_applicable"}:
            safe["status"] = learning["status"]
        # Reason codes may be displayed; accept code syntax, never arbitrary text.
        reason = learning.get("reason")
        if isinstance(reason, str) and 0 < len(reason) <= 100 and all(c in "abcdefghijklmnopqrstuvwxyz0123456789_" for c in reason):
            safe["reason"] = reason
        confidence = learning.get("confidence")
        if type(confidence) in (float, int) and 0 <= confidence <= 1:
            safe["confidence"] = confidence
        if safe:
            evidence["learning"] = safe
    return evidence


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured():
    return bool(os.environ.get("LAKESHARK_EVENTS_KEY")) and os.environ.get("LAKESHARK_API_URL") == API


def validate_event(value):
    if not isinstance(value, dict) or set(value) != {"name", "description", "food", "wood", "severity"}:
        raise ValueError("invalid event")
    for key, limit in (("name", 80), ("description", 280)):
        if not isinstance(value[key], str) or not 1 <= len(value[key].strip()) <= limit:
            raise ValueError("invalid event text")
    for key in ("food", "wood"):
        if type(value[key]) is not int or not -5 <= value[key] <= 5:
            raise ValueError("invalid event effect")
    if value["severity"] not in ("low", "medium", "high"):
        raise ValueError("invalid event severity")
    return {**value, "name": value["name"].strip(), "description": value["description"].strip()}


def reserve(connect):
    """Charge every attempt, even if it fails. Survives service restarts."""
    try:
        limit = min(500, max(0, int(os.environ.get("FRONTIER_AI_DAILY_LIMIT", "60"))))
    except ValueError:
        return False
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    now = time.time()
    from contextlib import closing
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("CREATE TABLE IF NOT EXISTS ai_budget (day TEXT PRIMARY KEY, calls INTEGER NOT NULL, last_call REAL NOT NULL)")
        row = con.execute("SELECT calls,last_call FROM ai_budget WHERE day=?", (today,)).fetchone()
        if limit == 0 or (row and (row[0] >= limit or now - row[1] < 3)):
            return False
        con.execute("DELETE FROM ai_budget WHERE day < ?", (today,))
        con.execute("INSERT INTO ai_budget VALUES (?,1,?) ON CONFLICT(day) DO UPDATE SET calls=calls+1,last_call=excluded.last_call", (today, now))
        con.commit()
        return True


def request_event(state, action, connect):
    if not configured():
        return None, {"mode": "local", "reason": "not configured"}
    if not LOCK.acquire(blocking=False):
        return None, {"mode": "local", "reason": "AI busy"}
    started = time.monotonic()
    request_id = str(uuid.uuid4())
    try:
        if not reserve(connect):
            return None, {"mode": "local", "reason": "request budget or pacing limit"}
        context = {k: state[k] for k in ("food", "wood", "population", "homes", "territory", "turn")}
        context["action"] = action
        context["recent_events"] = [item["event"][:80] for item in state["log"][:3]]
        # State is server-derived; no player text or identity is sent.
        req = urllib.request.Request(API, data=json.dumps({
            "question": "Generate a world event for the supplied settlement state.",
            "context": context, "idempotency_key": request_id,
        }).encode(), headers={
            "Authorization": "Bearer " + os.environ["LAKESHARK_EVENTS_KEY"],
            "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "ATRIUM/1.0 (+https://atriumgame.fun)",
        })
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=request_timeout()) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise InvalidResponse("response_too_large")
        body = json.loads(raw)
        if not isinstance(body, dict) or body.get("answer_type") != "json" or body.get("actions") != []:
            raise InvalidResponse("unexpected_response_contract")
        try:
            event = validate_event(body.get("answer_value"))
        except ValueError as exc:
            raise InvalidResponse("invalid_event") from exc
        evidence = response_evidence(body)
        evidence["request_id"] = request_id
        evidence["elapsed_ms"] = round((time.monotonic() - started) * 1000)
        return event, evidence
    except urllib.error.HTTPError as exc:
        details = {"http_status": exc.code}
        run_id = exc.headers.get("X-LakeShark-Run-Id") if exc.headers else None
        try:
            details["run_id"] = str(uuid.UUID(run_id))
        except (ValueError, TypeError, AttributeError):
            pass
        code = upstream_code(exc)
        if code:
            details["upstream_code"] = code
        return failure("upstream_http_error", started, request_id, **details)
    except (TimeoutError, socket.timeout):
        return failure("upstream_timeout", started, request_id)
    except urllib.error.URLError as exc:
        code = "upstream_timeout" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "upstream_unreachable"
        return failure(code, started, request_id)
    except InvalidResponse as exc:
        return failure(str(exc), started, request_id)
    except (json.JSONDecodeError, UnicodeError):
        return failure("invalid_json", started, request_id)
    except Exception as exc:
        # Type names aid diagnosis without leaking exception messages or credentials.
        LOGGER.error("world_event_adapter_error error_type=%s request_id=%s", type(exc).__name__, request_id)
        return failure("adapter_error", started, request_id)
    finally:
        LOCK.release()
