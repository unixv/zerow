import tempfile, unittest
from unittest.mock import patch
import lakeshark
from pathlib import Path
import app
class GameTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        app.DB=Path(self.tmp.name)/"save.sqlite3"
        self.client=app.app.test_client()
    def tearDown(self): self.tmp.cleanup()
    def test_turn_persistence_and_conflict(self):
        self.assertEqual(self.client.get("/api/state").json["turn"],0)
        self.assertEqual(self.client.post("/api/action",json={"action":"forage","turn":0}).json["turn"],1)
        self.assertEqual(self.client.get("/api/state").json["turn"],1)
        self.assertEqual(self.client.post("/api/action",json={"action":"forage","turn":0}).status_code,409)
        self.assertEqual(app.app.test_client().get("/api/state").json["turn"],0)
    def test_invalid_order(self):
        self.assertEqual(self.client.post("/api/action",json={"action":"hack","turn":0}).status_code,400)
        self.assertEqual(self.client.post("/api/action",json={"action":"forage","turn":True}).status_code,400)
        self.assertEqual(self.client.post("/api/action",json={"action":"forage","turn":0},headers={"Sec-Fetch-Site":"cross-site"}).status_code,403)
    def test_reset(self):
        self.client.post("/api/action",json={"action":"forage","turn":0})
        self.assertEqual(self.client.post("/api/reset",json={}).json["turn"],0)
        self.assertEqual(self.client.get("/api/state").json["turn"],0)
    def test_rule_validation(self):
        s=app.initial();s["wood"]=0
        with self.assertRaises(ValueError): app.advance(s,"build")
    def test_health(self):
        self.assertEqual(self.client.get("/health").json["game"],"frontier")

    def test_live_event_affects_game_and_evidence(self):
        event={"name":"Harvest windfall","description":"A fresh crop arrives.","food":5,"wood":2,"severity":"low"}
        evidence={"mode":"lakeshark","run_id":"c4af1f08-dab3-49cd-859b-5d40592d4c01","source":"provider","latency_ms":4417}
        with patch("lakeshark.request_event",return_value=(event,evidence)):
            state=self.client.post("/api/action",json={"action":"forage","turn":0}).json
        self.assertEqual(state["food"],36)
        self.assertEqual(state["wood"],14)
        self.assertEqual(state["execution"],evidence)
        self.assertEqual(self.client.get("/api/state").json["execution"],evidence)
    def test_invalid_order_does_not_call_provider(self):
        with patch("lakeshark.request_event") as call:
            self.client.post("/api/action",json={"action":"hack","turn":0})
            call.assert_not_called()
    def test_event_validation(self):
        valid={"name":"Frost","description":"Cold weather.","food":-5,"wood":0,"severity":"medium"}
        self.assertEqual(lakeshark.validate_event(valid),valid)
        for bad in ({**valid,"food":True},{**valid,"wood":6},{**valid,"population":4},{**valid,"severity":"unknown"}):
            with self.assertRaises(ValueError): lakeshark.validate_event(bad)
    def test_budget_persists(self):
        with patch.dict("os.environ",{"FRONTIER_AI_DAILY_LIMIT":"1"}):
            self.assertTrue(lakeshark.reserve(app.connect))
            self.assertFalse(lakeshark.reserve(app.connect))
    def test_fallback_labeled(self):
        with patch("lakeshark.request_event",return_value=(None,{"mode":"local","reason":"upstream unavailable"})):
            state=self.client.post("/api/action",json={"action":"forage","turn":0}).json
        self.assertEqual(state["execution"]["mode"],"local")

    def test_seed_catalog_matches_every_routine_question(self):
        import json
        catalog=json.loads((Path(__file__).resolve().parents[1]/"seeds/world-events.json").read_text())
        self.assertEqual({r["id"]:r["question"] for r in catalog},lakeshark.ROUTINE_QUESTIONS)
        self.assertEqual(len({r["question"] for r in catalog}),len(catalog))
        for row in catalog: lakeshark.validate_event(row["answer"])
        s=app.initial()
        for action in app.ACTIONS:
            self.assertEqual(lakeshark.event_question(s,action),lakeshark.ROUTINE_QUESTIONS[action])
            self.assertEqual(lakeshark.event_question(dict(s,turn=2),action),lakeshark.ROUTINE_QUESTIONS[action+"-alt"])
        self.assertEqual(lakeshark.event_question(dict(s,food=0),"forage"),lakeshark.ROUTINE_QUESTIONS["famine"])
        self.assertNotIn(lakeshark.event_question(dict(s,turn=6),"forage"),lakeshark.ROUTINE_QUESTIONS.values())
