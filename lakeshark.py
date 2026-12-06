"""Small, fail-closed LakeShark adapter; never exposes credentials or raw errors."""
import datetime
import json
import os
import threading
import time
import urllib.request
import uuid

API = "https://lakeshark.dev/api/answers/v1/questions"
LOCK = threading.Lock()
MAX_RESPONSE = 32768

# Stable scenario keys match approved LakeShark Knowledge questions exactly.
ROUTINE_QUESTIONS = {
    "famine": "ATRIUM routine event: emergency ration shortage",
    "forage": "ATRIUM routine event: berry picking expedition",
    "harvest": "ATRIUM routine event: woodland timber collection",
    "explore": "ATRIUM routine event: hillside reconnaissance",
    "build": "ATRIUM routine event: village construction work",
    "trade": "ATRIUM routine event: merchant caravan barter",
    "forage-alt": "ATRIUM routine event: orchard fruit gathering",
    "harvest-alt": "ATRIUM routine event: forest clearing labor",
    "explore-alt": "ATRIUM routine event: riverbank expedition",
    "build-alt": "ATRIUM routine event: homestead carpentry",
    "trade-alt": "ATRIUM routine event: roadside market exchange"
}


def event_question(state, action):
    # Periodic novel events carry material state in the question itself, not
    # just caller context. Routine results have bounded, reviewed effects.
    if (state["turn"] + 1) % 7 == 0:
        return ("Invent a novel settlement incident: day %d, provisions %d, timber %d, "
                "settlers %d, dwellings %d, regions %d, order %s." %
                (state["turn"] + 1, state["food"], state["wood"], state["population"],
                 state["homes"], state["territory"], action))
    if state["food"] <= (state["population"] + 1) // 2 + 5:
        return ROUTINE_QUESTIONS["famine"]
    variant = "-alt" if (state["turn"] // 2) % 2 else ""
    return ROUTINE_QUESTIONS[action + variant]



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
    try:
        if not reserve(connect):
            return None, {"mode": "local", "reason": "request budget or pacing limit"}
        context = {k: state[k] for k in ("food", "wood", "population", "homes", "territory", "turn")}
        context["action"] = action
        context["recent_events"] = [item["event"][:80] for item in state["log"][:3]]
        # State is server-derived; no player text or identity is sent.
        req = urllib.request.Request(API, data=json.dumps({
            "question": event_question(state, action),
            "context": context, "idempotency_key": str(uuid.uuid4()),
        }).encode(), headers={
            "Authorization": "Bearer " + os.environ["LAKESHARK_EVENTS_KEY"],
            "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": "ATRIUM/1.0 (+https://atriumgame.fun)",
        })
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=12) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError("oversized response")
        body = json.loads(raw)
        if not isinstance(body, dict) or body.get("answer_type") != "json" or body.get("actions") != []:
            raise ValueError("unexpected response contract")
        event = validate_event(body.get("answer_value"))
        run_id = str(uuid.UUID(body["run_id"]))
        source = body.get("source")
        if not isinstance(source, str) or not source or len(source) > 40:
            raise ValueError("missing source")
        evidence = {"mode": "lakeshark", "run_id": run_id, "source": source}
        for field in ("latency_ms", "input_tokens", "output_tokens"):
            value = body.get(field)
            if type(value) is int and 0 <= value <= 10000000:
                evidence[field] = value
        return event, evidence
    except Exception:
        # Never return raw upstream data or retry an uncertain request.
        return None, {"mode": "local", "reason": "upstream unavailable or invalid output"}
    finally:
        LOCK.release()
