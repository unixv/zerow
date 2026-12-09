import json, tempfile, unittest
import urllib.error
from unittest.mock import MagicMock, patch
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

    def test_learning_request_uses_bounded_timeout_and_real_evidence(self):
        event={"name":"Berry thicket","description":"Foragers find berries.","food":2,"wood":0,"severity":"low"}
        body={"answer_type":"json","answer_value":event,"actions":[],
              "run_id":"c4af1f08-dab3-49cd-859b-5d40592d4c01",
              "source":"provider","latency_ms":23922,"provider_calls":2}
        with patch.dict("os.environ",{"LAKESHARK_EVENTS_KEY":"test-only","LAKESHARK_API_URL":lakeshark.API,"LAKESHARK_TIMEOUT_SECONDS":"90","FRONTIER_AI_DAILY_LIMIT":"60"}), patch("lakeshark.urllib.request.build_opener") as opener:
            response=MagicMock()
            response.__enter__.return_value.read.return_value=json.dumps(body).encode()
            opener.return_value.open.return_value=response
            result,evidence=lakeshark.request_event(app.initial(),"forage",app.connect)
            self.assertEqual(result,event)
            self.assertEqual(evidence["provider_calls"],2)
            self.assertEqual(evidence["latency_ms"],23922)
            self.assertEqual(opener.return_value.open.call_args.kwargs["timeout"],90)

    def test_timeout_configuration_is_bounded(self):
        for raw,expected in (("12",30),("9999",100),("bad",90)):
            with patch.dict("os.environ",{"LAKESHARK_TIMEOUT_SECONDS":raw}):
                self.assertEqual(lakeshark.request_timeout(),expected)

    def test_timeout_and_http_failure_are_distinguishable_without_raw_data(self):
        failures=[(TimeoutError("sensitive detail"),"LakeShark request timed out"),
                  (urllib.error.HTTPError(lakeshark.API,403,"sensitive detail",{},None),"LakeShark HTTP 403")]
        for error,reason in failures:
            with patch.dict("os.environ",{"LAKESHARK_EVENTS_KEY":"test-only","LAKESHARK_API_URL":lakeshark.API}), patch("lakeshark.reserve",return_value=True), patch("lakeshark.urllib.request.build_opener") as opener:
                opener.return_value.open.side_effect=error
                result,evidence=lakeshark.request_event(app.initial(),"forage",app.connect)
                self.assertIsNone(result)
                self.assertEqual(evidence,{"mode":"local","reason":reason})
                opener.return_value.open.assert_called_once()
