import os, tempfile, unittest, json, sqlite3, threading
from datetime import datetime, timezone, timedelta
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import server, easyrecord as er

FEE=[{"name":"Ordinarie","validFrom":None,"lateEntryFee":False,"amountStandard":100},{"name":"Ordinarie 2","validFrom":"2027-05-01 09:00:00","lateEntryFee":False,"amountStandard":125},{"name":"Efteranmälan","validFrom":"2027-05-08 12:00:00","lateEntryFee":True,"amountStandard":200}]
BASE={"code":"abc27","name":"API TEST","startDate":"2027-05-15","endDate":"2027-05-16","city":"Jönköping","venueName":"Testarena","organizer":"Exempel IF","countryShort":"SWE","entryOpenFrom":"2027-03-01 00:00:00","lastOrdinaryEntry":"2027-05-08 11:59:59","lastLateEntry":"2027-05-12 23:59:00","entryStatus":"open","urlEntry":"https://easyrecord.se/entry?c=abc27","programmeAvailable":True}
EVENT={"className":"F15","classGender":"Women","classAgeMin":15,"classAgeMax":15,"eventName":"100 m","fees":FEE,"full":False,"relay":False}
class MockAPI:
    def __init__(self,items=None):self.items=items if items is not None else [dict(BASE),dict(BASE,code="foreign",countryShort="NOR")]
    def calendar(self,start,end):return self.items
    def programme(self,code):return dict(BASE,code=code,events=[EVENT])
class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.prev=server.DB
        server.DB=self.tmp.name+"/test.sqlite3";server.ADMIN="admin-test";server.CLUB="club-test";server.init()
    def tearDown(self):
        server.DB=self.prev;self.tmp.cleanup()
    def sync(self,items=None):
        return er.sync(server.connect,"2027-01-01","2027-12-31",MockAPI(items))
    def row(self):
        with server.connect() as c:return c.execute("SELECT * FROM competitions WHERE source='EasyRecord'").fetchone()
    def test_import_update_preserve(self):
        self.assertEqual(self.sync()["added"],1);r=self.row()
        self.assertFalse(r["published"]);self.assertFalse(r["location_verified"])
        self.assertEqual(self.sync()["updated"],1)
        with server.connect() as c:
            c.execute("UPDATE competitions SET location_verified=1,published=1,self_registration=1 WHERE id=?",(r["id"],))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM registrations").fetchone()[0],3)
        self.sync();r2=self.row()
        self.assertEqual(r["id"],r2["id"]);self.assertTrue(r2["published"]);self.assertTrue(r2["self_registration"])
        self.sync([dict(BASE,city="Oslo")]);self.assertFalse(self.row()["location_verified"]);self.assertFalse(self.row()["published"])
    def test_missing_programme(self):
        self.sync([dict(BASE,programmeAvailable=False)])
        self.assertTrue(json.loads(self.row()["easy_meta"])["issue"]);self.assertEqual(json.loads(self.row()["classes"]),[])
    def test_fees(self):
        event=er.classes_from([EVENT])[0]["events"][0]
        self.assertEqual(er.fee_at(event,datetime(2027,4,30)),(100,0,100))
        self.assertEqual(er.fee_at(event,datetime(2027,5,1,9)),(125,0,125))
        self.assertEqual(er.fee_at(event,datetime(2027,5,8,12)),(125,75,200))
        self.assertIsNone(er.fee_at({"fees":[{"amountStandard":None}]},datetime(2027,4,30)))
    def test_auth_response(self):
        with patch.dict(os.environ,{"EASYRECORD_USERNAME":"fake","EASYRECORD_PASSWORD":"fake"}):
            client=er.Client()
            with patch.object(client,"request",return_value={"token":"test.jwt.value"}) as req:
                client.authenticate();self.assertEqual(client.token,"test.jwt.value")
                req.assert_called_once_with("user/authenticate",{"username":"fake","password":"fake"},False)
            with patch.object(client,"request",return_value={"unexpected":"secret"}):
                with self.assertRaises(er.APIError):client.authenticate()
    def test_http_and_registration(self):
        self.sync();cid=self.row()["id"]
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        base="http://127.0.0.1:"+str(http.server_port)
        cookie=""
        def call(path,body=None):
            req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json","Cookie":cookie})
            try:
                with urlopen(req,timeout=5) as r:return r.status,json.load(r),r.headers
            except HTTPError as r:return r.code,json.load(r),r.headers
        try:
            self.assertEqual(call("/api/admin/easyrecord/status")[0],403)
            self.assertEqual(call("/api/admin/easyrecord/location/"+str(cid),{"verified":True})[0],403)
            status,_,headers=call("/api/login",{"password":"admin-test"});self.assertEqual(status,200)
            cookie=headers["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],400)
            self.assertEqual(call("/api/admin/easyrecord/location/"+str(cid),{"verified":True})[0],200)
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],200)
            self.assertTrue(any(x["id"]==cid for x in call("/api/competitions")[1]))
            data={"competition_id":cid,"name":"Test","birth_year":2012,"gender":"F","email":"test@example.invalid","class_name":"F15","events":["100 m"],"other_info":"Samåkning","club_password":"club-test","publication_ack":True,"quoted_total":200}
            with patch.object(er,"local_now",return_value=datetime(2027,5,7,11,59,58)), patch.object(server,"deadline_now",return_value=datetime(2027,5,7,9,59,58,tzinfo=timezone.utc)):
                row=next(x for x in call("/api/competitions")[1] if x["id"]==cid)
                self.assertEqual(row["internal_label"],"2027-05-07 kl. 11:59:59")
                self.assertEqual(row["internal_status"],"open")
                self.assertEqual(row["entry_url"],BASE["urlEntry"])
                self.assertEqual(call("/api/register",data)[0],400)
                status,resp,_=call("/api/register",dict(data,quoted_total=125));self.assertEqual(status,201);self.assertEqual(resp["late_surcharge"],0)
            for instant in (datetime(2027,5,7,9,59,59,tzinfo=timezone.utc),datetime(2027,5,8,10,tzinfo=timezone.utc)):
                with patch.object(server,"deadline_now",return_value=instant):
                    row=next(x for x in call("/api/competitions")[1] if x["id"]==cid)
                    self.assertEqual(row["internal_status"],"closed")
                    code,resp,_=call("/api/register",dict(data,quoted_total=125))
                    self.assertEqual(code,409);self.assertEqual(resp["code"],"internal_closed")
            self.assertEqual(call("/api/public-entries/"+str(cid))[1][0]["other_info"],"Samåkning")
            call("/api/admin/self-registration/"+str(cid),{"self_registration":True})
            self.assertEqual(call("/api/register",data)[0],400)
            self.assertEqual(call("/api/admin/send/1",{})[0],404)
        finally:http.shutdown();http.server_close();t.join()
    def test_internal_deadlines(self):
        manual={"source":"Manuell","regular_deadline":"2027-04-04","final_deadline":"2027-04-06","url":"https://example.invalid/meet"}
        d=server.deadline_info(manual,datetime(2027,4,3,21,59,58,tzinfo=timezone.utc))
        self.assertEqual(d["internal_label"],"2027-04-03 kl. 23:59:59")
        self.assertEqual(d["ordinary_label"],"2027-04-04 kl. 23:59:59")
        self.assertEqual(d["final_label"],"2027-04-06 kl. 23:59:59")
        self.assertEqual(d["internal_status"],"open")
        self.assertEqual(server.deadline_info(manual,datetime(2027,4,3,21,59,59,tzinfo=timezone.utc))["internal_status"],"closed")
        # Summer-time transition: exactly 24 elapsed hours, not merely previous calendar day.
        easy={"source":"EasyRecord","easy_meta":{"lastOrdinaryEntry":"2027-03-28 15:00:00","urlEntry":"https://easyrecord.se/entry?c=test"},"url":"https://example.invalid"}
        d=server.deadline_info(easy,datetime(2027,3,27,12,tzinfo=timezone.utc))
        self.assertEqual(d["internal_label"],"2027-03-27 kl. 14:00:00")
        self.assertEqual(d["entry_url"],easy["easy_meta"]["urlEntry"])
        self.assertEqual(server.deadline_info(dict(easy,easy_meta={}))["internal_status"],"unknown")
        self.assertEqual(server.deadline_info(dict(manual,self_registration=1))["internal_status"],"self")
    def test_senior_aliases(self):
        for name,gender,api_gender in [("Kvinnor","F","Women"),("Män","P","Men"),("KS","F","Women"),("MS","P","Men")]:
            cl=er.classes_from([dict(EVENT,className=name,classGender=api_gender,classAgeMin=23,classAgeMax=125)])[0]
            self.assertIsNone(cl["age"])
            for age in (10,15,20,22,25,40,70):
                self.assertTrue(server.valid_class(cl,gender,2027-age,2027,[cl]))
                self.assertFalse(server.valid_class(cl,"P" if gender=="F" else "F",2027-age,2027,[cl]))
            server.validate_competition_classes([{"name":name,"gender":gender,"age":None,"events":[{"name":"100 m","fee":100,"late_fee":150}]}])
    def test_settings_access_persistence_and_password(self):
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        base="http://127.0.0.1:"+str(http.server_port)
        cookie=""
        def call(path,body=None):
            req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json","Cookie":cookie})
            try:
                with urlopen(req,timeout=5) as r:return r.status,json.load(r),r.headers
            except HTTPError as r:return r.code,json.load(r),r.headers
        settings={"youth_limit":425,"senior_limit":325,"bankgiro":"123-4567","reimbursement_url":"https://www.ikhp.se/test/","new_club_password":"new-club-test"}
        try:
            self.assertEqual(call("/api/settings")[1]["youth_limit"],350)
            self.assertEqual(call("/api/admin/settings")[0],403)
            self.assertEqual(call("/api/admin/settings",settings)[0],403)
            status,_,headers=call("/api/login",{"password":"admin-test"});self.assertEqual(status,200)
            cookie=headers["Set-Cookie"].split(";")[0]
            self.assertEqual(call("/api/admin/settings",dict(settings,youth_limit=-1))[0],400)
            self.assertEqual(call("/api/admin/settings",dict(settings,reimbursement_url="javascript:alert(1)"))[0],400)
            self.assertEqual(call("/api/admin/settings",dict(settings,new_club_password="short"))[0],400)
            self.assertEqual(call("/api/admin/settings",settings)[0],200)
            public=call("/api/settings")[1];self.assertEqual(public["youth_limit"],425);self.assertEqual(public["senior_limit"],325)
            self.assertEqual(set(public),{"youth_limit","senior_limit","bankgiro","reimbursement_url"})
            self.assertNotIn("new-club-test",json.dumps(public))
            server.init()
            self.assertEqual(call("/api/settings")[1],public)
            with server.connect() as c:
                stored=c.execute("SELECT value FROM settings WHERE key='club_hash'").fetchone()["value"]
                self.assertTrue(server.verify("new-club-test",stored));self.assertFalse(server.verify("club-test",stored))
            self.assertEqual(call("/api/admin/settings",dict(settings,new_club_password=""))[0],200)
            with server.connect() as c:self.assertEqual(c.execute("SELECT value FROM settings WHERE key='club_hash'").fetchone()["value"],stored)
            # Actual registration accepts changed password; former password is rejected.
            data={"competition_id":1,"name":"Test","birth_year":2012,"gender":"F","email":"test@example.invalid","class_name":"F15","events":["100 m"],"other_info":"","club_password":"club-test","publication_ack":True}
            self.assertEqual(call("/api/register",data)[0],403)
            with patch.object(server,"deadline_now",return_value=datetime(2027,1,1,tzinfo=timezone.utc)):
                self.assertEqual(call("/api/register",dict(data,club_password="new-club-test"))[0],201)
            with patch.object(server,"deadline_now",return_value=datetime(2027,6,1,tzinfo=timezone.utc)):
                self.assertEqual(call("/api/register",dict(data,club_password="new-club-test"))[0],409)
        finally:http.shutdown();http.server_close();t.join()
    def test_exclusion_sorting_and_resync(self):
        self.sync();cid=self.row()["id"]
        with server.connect() as c:
            c.execute("UPDATE competitions SET date='2027-06-13' WHERE id=?",(cid,))
            c.execute("UPDATE competitions SET date='2027-07-01' WHERE id=1")
            c.execute("UPDATE competitions SET date='2026-01-01' WHERE id=2")
        http=server.ThreadingHTTPServer(("127.0.0.1",0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start()
        base="http://127.0.0.1:"+str(http.server_port)
        cookie=""
        def call(path,body=None):
            req=Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={"Content-Type":"application/json","Cookie":cookie})
            try:
                with urlopen(req,timeout=5) as r:return r.status,json.load(r),r.headers
            except HTTPError as r:return r.code,json.load(r),r.headers
        try:
            self.assertEqual(call("/api/admin/exclude-competition/"+str(cid),{})[0],403)
            status,_,headers=call("/api/login",{"password":"admin-test"});self.assertEqual(status,200)
            cookie=headers["Set-Cookie"].split(";")[0]
            with patch.object(er,"local_now",return_value=datetime(2027,1,1)):
                self.assertEqual([x["id"] for x in call("/api/admin/competitions")[1]],[cid,1,2])
            self.assertEqual(call("/api/admin/easyrecord/location/"+str(cid),{"verified":True})[0],200)
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],200)
            self.assertTrue(any(x["id"]==cid for x in call("/api/competitions")[1]))
            self.assertEqual(call("/api/admin/exclude-competition/"+str(cid),{})[0],200)
            self.assertEqual(call("/api/admin/exclude-competition/"+str(cid),{})[0],200)
            self.assertFalse(any(x["id"]==cid for x in call("/api/competitions")[1]))
            self.assertFalse(any(x["id"]==cid for x in call("/api/admin/competitions")[1]))
            self.assertEqual(call("/api/admin/competition/"+str(cid),{"published":True})[0],400)
            self.assertEqual(call("/api/public-entries/"+str(cid))[0],404)
            self.assertEqual(call("/api/admin/exclude-competition/1",{})[0],200)
            self.assertTrue(any(x["competition_id"]==1 for x in call("/api/admin/registrations")[1]))
            server.init()
            changed=dict(BASE,name="Ändrat namn",startDate="2027-08-01",endDate="2027-08-02")
            mock=MockAPI([changed])
            with patch.object(mock,"programme",side_effect=AssertionError("Borttagen tävling ska inte hämta program")):
                result=er.sync(server.connect,"2027-01-01","2027-12-31",mock)
                self.assertEqual(result["skipped"],1)
                self.assertEqual(result["added"],0)
            self.assertFalse(any(x["id"]==cid for x in call("/api/admin/competitions")[1]))
            item={"name":"Test Roster","date":"2027-04-04","regular_deadline":"2027-03-20","final_deadline":"2027-03-30","country":"SE","url":"https://meets.rosterathletics.com/test1","classes":[{"name":"F13","gender":"F","age":13,"events":[{"name":"60 m","fee":100,"late_fee":150}]}]}
            with patch.object(er,"local_now",return_value=datetime(2027,1,4)):
                self.assertEqual(call("/api/admin/import-roster",{"competitions":[item]})[1]["added"],1)
                roster_id=next(x["id"] for x in call("/api/admin/competitions")[1] if x["name"]=="Test Roster")
                self.assertEqual(call("/api/admin/exclude-competition/"+str(roster_id),{})[0],200)
                self.assertEqual(call("/api/admin/import-roster",{"competitions":[dict(item,name="Roster nytt namn")]})[1]["skipped"],1)
                self.assertFalse(any(x["id"]==roster_id for x in call("/api/admin/competitions")[1]))
        finally:http.shutdown();http.server_close();t.join()
    def test_migration(self):
        with server.connect() as c:
            c.execute("UPDATE registrations SET other_info='bevarad' WHERE id=1")
            # Simulate v17 columns missing, retain original data.
            c.execute("DROP INDEX easyrecord_code")
            c.execute("DROP INDEX webcalendar_code")
            c.execute("DROP INDEX roster_web_code")
            for column in ("external_code","location_verified","easy_meta","excluded_at"):c.execute("ALTER TABLE competitions DROP COLUMN "+column)
        server.init()
        with server.connect() as c:self.assertEqual(c.execute("SELECT other_info FROM registrations WHERE id=1").fetchone()[0],"bevarad")
if __name__=="__main__":unittest.main()
