import tempfile, unittest, sqlite3
from pathlib import Path
from admin_panel import create_app,seed

class Panel(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        seed(self.path)
        self.c=create_app(self.path,password="testpassword123456").test_client()
    def post(self,path,**kw):
        return self.c.post(path,json=kw,headers={"X-Admin":"1"})
    def login(self):
        self.assertEqual(self.post("/login",password="testpassword123456").status_code,200)
    def test_access(self):
        self.assertEqual(self.c.get("/api/state").status_code,401)
        self.assertEqual(self.post("/login",password="bad").status_code,401)
        self.login()
        self.assertEqual(self.c.post("/api/action",json={}).status_code,403)
        state=self.c.get("/api/state").json
        self.assertFalse(set(state["users"][0]) & {"session","tg","wa"})
        self.assertFalse(set(state["logs"][0]) & {"body","addr"})
        self.post("/logout")
        self.assertEqual(self.c.get("/api/state").status_code,401)
    def test_weights(self):
        self.login()
        for weights,status in [([1,2,3,4],400),([10,20,30,40],200)]:
            self.assertEqual(self.post("/api/action",op="weights",weights=weights).status_code,status)
        self.assertEqual(self.c.get("/api/state").json["weights"],[10,20,30,40])
    def test_broadcast(self):
        self.login()
        draft=self.post("/api/action",op="preview",text="tes",channel="both").json
        self.post("/api/action",op="pause",id=1,paused=True)
        r=self.post("/api/action",op="send",code=draft["code"])
        self.assertEqual(r.json["count"],draft["tg"]+draft["wa"]-2)
        self.assertEqual(self.post("/api/action",op="send",code=draft["code"]).status_code,409)
