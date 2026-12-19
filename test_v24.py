"""Fixed rolling import window, simulated providers, no external traffic."""
import json, tempfile, threading, unittest
from datetime import date, datetime
from unittest.mock import patch
from urllib.request import Request, urlopen
import server, easyrecord as er, webcalendar as wc
from webcalendar_browser import roster_cards
from test_easyrecord import BASE, MockAPI

DAY=date(2026,12,19)
FIRST='2026-12-19'
LAST='2027-03-19'
OUT='2027-03-20'

class Window(unittest.TestCase):
    def test_calendar_months(self):
        for today,end in [('2026-12-19',LAST),('2027-01-31','2027-04-30'),('2023-11-30','2024-02-29'),('2026-11-30','2027-02-28')]:
            self.assertEqual(er.import_window(date.fromisoformat(today)),{'fromDate':today,'toDate':end})
    def test_track_cards(self):
        cards=''.join(f'<a href="/Home/Competition?comp={i}"><div class="card upcoming-banner"><h5>Tävling {i}</h5><div>{d}</div><div>Huddinge</div></div></a>' for i,d in enumerate(['18 Dec','19 Dec','19 Mar','20 Mar'],1))
        self.assertEqual(set(wc.track_list('<h5>Upcoming competitions</h5>'+cards,DAY)),{'2','3'})
    def test_wa_cards(self):
        cards=''.join(f'<div class="bs-callout-orange"><h6>Test {i} - Västerås</h6><div>{d}</div><div>Senast 2026-12-01 <a href="/registration/{i}">Anmälan</a></div></div>' for i,d in enumerate(['2026-12-18',FIRST,LAST,OUT],1))
        self.assertEqual({r['code'] for r in wc.wa_list('<h5>Kommande tävlingar</h5>'+cards+'<h5>Senaste resultaten</h5>',DAY)},{'2','3'})
    def test_roster_cards(self):
        cards=[dict(name=str(i),country='Sweden',date=d,cancelled=False) for i,d in enumerate(['12/18/2026','12/19/2026','03/19/2027','03/20/2027'])]
        self.assertEqual(len(roster_cards(cards,DAY)),2)

class Database(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.old=server.DB
        server.DB=self.tmp.name+'/test.db';server.ADMIN='admin-test';server.CLUB='club-test';server.init()
    def tearDown(self):
        server.DB=self.old;self.tmp.cleanup()
    def test_easyrecord_preserves_outside_window(self):
        def item(code,day):return dict(BASE,code=code,name=code,startDate=day,endDate=day,urlEntry='https://easyrecord.se/'+code)
        old=[item('old','2026-12-18'),item('later',OUT),item('missing','2027-01-01')]
        er.sync(server.connect,'2026-01-01','2027-12-31',MockAPI(old))
        with server.connect() as c:c.execute("UPDATE competitions SET published=1,location_verified=1 WHERE source='EasyRecord'")
        api=MockAPI([item('start',FIRST),item('end',LAST),dict(old[0],name='changed outside',countryShort='NOR'),item('future','2027-05-01')])
        with patch.object(api,'programme',wraps=api.programme) as prog:
            self.assertEqual(er.sync(server.connect,FIRST,LAST,api)['added'],2)
            self.assertEqual([x.args[0] for x in prog.call_args_list],['start','end'])
        with server.connect() as c:
            rows={r['external_code']:r for r in c.execute("SELECT * FROM competitions WHERE source='EasyRecord'")}
        self.assertEqual(set(rows),{'old','later','missing','start','end'})
        for k in ('old','later'):
            self.assertTrue(rows[k]['published']);self.assertEqual(rows[k]['name'],k)
        self.assertFalse(rows['missing']['published'])
    def test_http_fixed_window_and_roster(self):
        http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        t=threading.Thread(target=http.serve_forever,daemon=True);t.start();cookie=''
        def call(path,body=None):
            req=Request('http://127.0.0.1:'+str(http.server_port)+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json','Cookie':cookie})
            with urlopen(req,timeout=5) as r:return r.status,json.load(r),r.headers
        try:
            _,_,headers=call('/api/login',{'password':'admin-test'});cookie=headers['Set-Cookie'].split(';')[0]
            done=threading.Event()
            with patch.object(er,'local_now',return_value=datetime(2026,12,19)),patch.object(er,'configured',return_value=True),patch.object(er,'sync',side_effect=lambda *a:done.set()) as sync:
                self.assertEqual(call('/api/admin/easyrecord/status')[1]['window'],{'fromDate':FIRST,'toDate':LAST})
                self.assertEqual(call('/api/admin/easyrecord/sync',{'fromDate':'1900-01-01','toDate':'2099-12-31'})[0],202)
                self.assertTrue(done.wait(2));sync.assert_called_once_with(server.connect,FIRST,LAST)
                items=[dict(name='Roster '+str(i),date=d,regular_deadline='2026-12-01',final_deadline='2026-12-10',country='SE',url='https://meets.rosterathletics.com/test'+str(i),classes=[{'name':'F13','gender':'F','age':13,'events':[{'name':'60 m','fee':100,'late_fee':150}]}]) for i,d in enumerate(['2026-12-18',FIRST,LAST,OUT])]
                self.assertEqual(call('/api/admin/import-roster',{'competitions':items})[1],{'added':2,'skipped':2,'outside_window':2})
                rows=call('/api/admin/competitions')[1]
                self.assertEqual({r['date'] for r in rows if r['source']=='Roster Athletics'},{FIRST,LAST})
        finally:http.shutdown();http.server_close();t.join()

if __name__=='__main__':unittest.main()
