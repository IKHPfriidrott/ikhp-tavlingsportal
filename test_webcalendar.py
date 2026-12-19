"""Simulated HTML based on public calendar structure, no external traffic."""
import json, tempfile, unittest, threading, os
from datetime import date
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import server, webcalendar as wc

TRACK_CAL="""<h5>Kommande tävlingar</h5><table><tr><td>27-01-08/10</td><td><a href="/Home/Competition?comp=751">Scandic Indoor Games</a></td><td>Huddinge</td><td>SWE</td></tr><tr><td>27-01-29</td><td><a href="/Home/Competition?comp=743">Foreign test</a></td><td>Oslo</td><td>NOR</td></tr></table>"""
DETAIL="""<h2>Scandic Indoor Games</h2><p>Datum: 08 jan – 10 jan</p><p>Anmäl senast: fre 1 jan 23:59</p><p>Nation: SWE</p><p>Ort: Huddinge</p><p>Arena: Storängshallen</p><p>Arrangör: Huddinge AIS</p><h3>Grenprogram</h3><h4>M</h4><p>fre 08 jan</p><p>200m, Höjd, Höjd</p><p>lör 09 jan</p><p>400m, Höjd</p><h4>K</h4><p>sön 10 jan</p><p>60m, Kula</p><h4>F15</h4><p>lör 09 jan</p><p>60m häck, Längd</p><p>sön 10 jan</p><p>60m, 1000m, Kula</p>"""
WA="""<h4>Aktuella tävlingar</h4><h5>Kommande tävlingar</h5><div><h6>Nyårskastet - Västerås</h6><p>2026-12-31</p><p><a href="https://example.org/inbjudan">Inbjudan</a></p><p>Senast 2026-12-28 · <a href="/registration/916">Anmälan</a></p></div><div><h6>Utland - Oslo</h6><p>2027-01-10</p><p>Senast 2027-01-01 <a href="/registration/999">Anmälan</a></p></div><div><h6>Senare - Örebro</h6><p>2027-03-06</p><p>Anmälan öppnar 2027-01-01</p></div><h5>Senaste resultaten</h5><h6>Gamla - Västerås</h6><p>2026-12-01</p>"""
TODAY=date(2026,12,19)
class Client:
    def get(self,url):
        if url==wc.BASES["track"]:return TRACK_CAL
        if url==wc.BASES["webathletics"]:return WA
        if url.endswith("751"):return DETAIL
        if url.endswith("743"):return DETAIL.replace("SWE","NOR")
        raise AssertionError(url)
class TestWeb(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.old=server.DB
        server.DB=self.tmp.name+"/test.db";server.ADMIN="admin-test";server.CLUB="club-test";server.init()
    def tearDown(self):
        server.DB=self.old;self.tmp.cleanup()
    def sync(self,key):return wc.sync(server.connect,key,Client(),TODAY)
    def row(self,source):
        with server.connect() as c:return c.execute("SELECT * FROM competitions WHERE source=? ORDER BY date",(source,)).fetchone()
    def test_track(self):
        self.assertEqual(self.sync("track"),dict(added=1,updated=0,skipped=1,errors=0))
        r=self.row("Track & Field");self.assertFalse(r["published"]);self.assertFalse(r["location_verified"])
        d=server.competition_public(r);self.assertEqual(d["internal_label"],"2026-12-31 kl. 23:59:00");self.assertIsNone(d["final_label"])
        self.assertEqual([x["name"] for x in d["classes"]],["MS","KS","F15"])
        self.assertEqual(len(d["classes"][0]["events"]),4);self.assertEqual(d["classes"][2]["events"][0]["day"],"2027-01-09")
        self.assertFalse(d["classes"][2]["events"][0]["available"])
        self.assertEqual(self.sync("track")["updated"],1)
        with server.connect() as c:c.execute("UPDATE competitions SET excluded_at='now' WHERE id=?",(r["id"],))
        self.assertEqual(self.sync("track")["skipped"],2)
    def test_webathletics(self):
        self.assertEqual(self.sync("webathletics")["added"],2)
        r=self.row("WebAthletics");self.assertEqual(r["external_code"],"916")
        m=json.loads(r["easy_meta"]);self.assertEqual(m["urlEntry"],"https://webathletics.se/registration/916")
        self.assertEqual(m["lastOrdinaryEntry"],"2026-12-28 23:59:59")
        self.assertEqual(json.loads(r["classes"]),[])
        self.assertEqual(self.sync("webathletics")["updated"],2)
    def test_web_http_and_completion(self):
        self.sync("track");r=self.row("Track & Field");cid=r["id"]
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start();cookie=""
        def call(path,body=None):
            req=Request("http://127.0.0.1:"+str(http.server_port)+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json","Cookie":cookie})
            try:
                with urlopen(req,timeout=5) as res:return res.status,json.load(res),res.headers
            except HTTPError as res:return res.code,json.load(res),res.headers
        try:
            self.assertEqual(call("/api/admin/webcalendar/status")[0],403)
            self.assertEqual(call("/api/admin/webcalendar/complete/"+str(cid),{})[0],403)
            _,_,headers=call("/api/login",{"password":"admin-test"});cookie=headers["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],400)
            self.assertEqual(call("/api/admin/easyrecord/location/"+str(cid),{"verified":True})[0],200)
            classes=json.loads(r["classes"])
            for cl in classes:
                for e in cl["events"]:e["fee"]=95;e["late_fee"]=None
            meta=json.loads(r["easy_meta"]);data={"classes":classes,"regular":meta["lastOrdinaryEntry"],"final":None,"signature":meta["program_signature"]}
            self.assertEqual(call("/api/admin/webcalendar/complete/"+str(cid),data)[0],200)
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],200)
            self.sync("track");updated=self.row("Track & Field")
            self.assertTrue(updated["published"]);self.assertEqual(json.loads(updated["classes"])[0]["events"][0]["fee"],95)
            self.assertIsNone(json.loads(updated["classes"])[0]["events"][0]["late_fee"])
            self.assertEqual(server.event_info(updated,json.loads(updated["classes"])[0],["200m"]),(95,0,95))
        finally:http.shutdown();http.server_close();t.join()
    def test_cross_source_duplicate(self):
        with server.connect() as c:c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,classes) VALUES(?,?,?,?,?)",("Scandic Indoor Games","2027-01-08","","","[]"))
        self.assertEqual(self.sync("track")["added"],0)
if __name__=="__main__":unittest.main()
