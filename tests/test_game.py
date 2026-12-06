import tempfile, unittest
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
