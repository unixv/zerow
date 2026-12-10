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

    def test_entrypoint_does_not_reuse_stale_game_assets(self):
        response=self.client.get("/")
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.assertIn(b"game.js?v=world-events-v2",response.data)
        self.assertIn(b"style.css?v=world-events-v2",response.data)
        response.close()

    def test_fallbacks_do_not_repeat_recent_events(self):
        state=app.initial()
        for _ in range(15):
            recent={entry["event"] for entry in state["log"][:2]}
            state=app.advance(state,"forage")
            self.assertNotIn(state["log"][0]["event"],recent)

    def test_saved_turn_explains_order_consumption_and_growth(self):
        state=app.initial()
        state.update(turn=2,homes=2)
        event={"name":"Quiet","description":"Nothing changes.","food":0,"wood":0}
        result=app.advance(state,"forage",event)
        entry=result["log"][0]
        self.assertEqual(entry["upkeep"],3)
        self.assertEqual(entry["net"]["population"],1)
        self.assertEqual(entry["net"]["food"],6)
        self.assertEqual(state["population"],4)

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
