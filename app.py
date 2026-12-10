import os, json, secrets, hashlib, sqlite3, random
from pathlib import Path
from contextlib import closing
from flask import Flask, request, jsonify, send_from_directory, make_response
import lakeshark

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 2048
DB = Path(os.environ.get("FRONTIER_DB", "/opt/zerow/data/frontier.sqlite3"))
ACTIONS = {"forage": (9,0,0), "harvest": (0,8,0), "explore": (-3,0,1), "build": (0,-10,0), "trade": (6,-4,0)}
EVENTS = [
    {"name":"Early frost","description":"A cold front destroys part of the harvest.","food":-4,"wood":0},
    {"name":"Abandoned cache","description":"Scouts uncover a store of dry timber.","food":0,"wood":5},
    {"name":"Passing caravan","description":"Travelers share provisions with your settlement.","food":4,"wood":0},
    {"name":"Quiet skies","description":"A clear day lets the settlement work undisturbed.","food":0,"wood":0}
]
def initial():
    return dict(turn=0,food=24,wood=12,population=4,homes=1,territory=1,log=[],status="active",source="local simulation")
def validate_order(s, action):
    if s["status"]!="active": raise ValueError("Expedition finished")
    if action not in ACTIONS: raise ValueError("Unknown action")
    food,wood,territory=ACTIONS[action]
    if s["food"]+food<0 or s["wood"]+wood<0: raise ValueError("Insufficient resources")

def fallback_event(s):
    recent={item["event"] for item in s["log"][:2]}
    choices=[event for event in EVENTS if event["name"] not in recent]
    return random.Random((s["turn"]+1)*91).choice(choices or EVENTS)

def advance(s, action, event=None, evidence=None):
    validate_order(s, action)
    before=s
    food,wood,territory=ACTIONS[action]
    s=dict(s,turn=s["turn"]+1,food=s["food"]+food,wood=s["wood"]+wood,territory=s["territory"]+territory)
    if action=="build": s["homes"]+=1
    if s["turn"]%3==0 and s["food"]>=12 and s["population"]<s["homes"]*4: s["population"]+=1
    event=event if event is not None else fallback_event(before)
    evidence=evidence or {"mode":"local","reason":"local simulation"}
    s["source"]=evidence["mode"]
    s["execution"]=evidence
    upkeep=(s["population"]+1)//2
    s["food"]=max(0,s["food"]-upkeep+event["food"])
    s["wood"]=max(0,s["wood"]+event["wood"])
    if s["food"]==0: s["population"]-=1
    if s["population"]<=0: s["status"]="lost"
    elif s["territory"]>=5 and s["homes"]>=3 and s["population"]>=6: s["status"]="won"
    net={key:s[key]-before[key] for key in ("food","wood","population","homes","territory")}
    s["log"]=[dict(turn=s["turn"],action=action,event=event["name"],description=event["description"],food=event["food"],wood=event["wood"],severity=event.get("severity","local"),execution=evidence,upkeep=upkeep,net=net)]+s["log"][:19]
    return s
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB,timeout=5)
    con.execute("CREATE TABLE IF NOT EXISTS saves (token TEXT PRIMARY KEY, state TEXT NOT NULL)")
    return con
def token():
    raw=request.cookies.get("frontier_save","")
    if len(raw)!=64 or any(c not in "0123456789abcdef" for c in raw): return None
    return hashlib.sha256(raw.encode()).hexdigest()
def respond(s,raw=None):
    r=make_response(jsonify({**s,"ai_configured":lakeshark.configured()}))
    r.headers["Cache-Control"]="no-store"
    if raw: r.set_cookie("frontier_save",raw,httponly=True,samesite="Strict",secure=os.environ.get("ZEROW_SECURE_COOKIES","1")=="1",max_age=2592000)
    return r
@app.get("/")
def index():
    response=send_from_directory("static","index.html",max_age=0)
    response.headers["Cache-Control"]="no-store"
    return response
@app.get("/health")
def health(): return jsonify(ok=True,game="frontier",version="world-events-v2")
@app.get("/api/state")
def state():
    with closing(connect()) as con:
        key=token()
        row=con.execute("SELECT state FROM saves WHERE token=?",(key,)).fetchone() if key else None
        if row: return respond(json.loads(row[0]))
        # Viewing a public page never writes a new database record.
        return respond(initial())
@app.post("/api/action")
def action():
    if not request.is_json or request.headers.get("Sec-Fetch-Site")=="cross-site": return jsonify(error="Same-site JSON required"),403
    data=request.get_json(silent=True)
    if not isinstance(data,dict) or type(data.get("turn")) is not int or not isinstance(data.get("action"),str): return jsonify(error="Invalid action"),400
    key=token()
    raw=None
    # Validate the order before spending any provider budget.
    with closing(connect()) as con:
        row=con.execute("SELECT state FROM saves WHERE token=?",(key,)).fetchone() if key else None
    s=json.loads(row[0]) if row else initial()
    if data["turn"]!=s["turn"]: return jsonify(error="State changed; reload your game"),409
    try: validate_order(s,data["action"])
    except ValueError as e: return jsonify(error=str(e)),400
    # Never hold a SQLite write lock across network I/O.
    event,evidence=lakeshark.request_event(s,data["action"],connect)
    new=advance(s,data["action"],event,evidence)
    with closing(connect()) as con:
        con.execute("BEGIN IMMEDIATE")
        current=con.execute("SELECT state FROM saves WHERE token=?",(key,)).fetchone() if key else None
        if current!=row: return jsonify(error="State changed; reload your game"),409
        if not row:
            raw=secrets.token_hex(32)
            key=hashlib.sha256(raw.encode()).hexdigest()
        con.execute("INSERT INTO saves VALUES (?,?) ON CONFLICT(token) DO UPDATE SET state=excluded.state",(key,json.dumps(new)))
        con.commit()
        return respond(new,raw)
@app.post("/api/reset")
def reset():
    if not request.is_json or request.headers.get("Sec-Fetch-Site")=="cross-site": return jsonify(error="Same-site JSON required"),403
    with closing(connect()) as con:
        con.execute("DELETE FROM saves WHERE token=?",(token(),));con.commit()
    r=respond(initial());r.delete_cookie("frontier_save");return r
if __name__=="__main__":
    app.run(host="0.0.0.0",port=8000,threaded=True)
