"""Regression tests for the Roster calendar filter and safe partial import."""
import base64,json,tempfile,unittest,os,shutil
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from urllib.parse import urlsplit,parse_qs
from urllib.robotparser import RobotFileParser
import webcalendar_browser as rb
import webcalendar as wc
import server

DAY=date(2026,12,20)
END=date(2027,3,20)
def card(day,name="Test",country="Göteborg, Sweden"):
    return dict(name=name,date=day.strftime("%m/%d/%Y"),country=country,cancelled=False)
def robot():
    r=RobotFileParser();r.parse(["User-agent: *","Allow: /"]);return r

class RosterFilter(unittest.TestCase):
    def test_exact_url(self):
        val=parse_qs(urlsplit(rb.roster_list_url(DAY,END)).query)["filter"][0]
        self.assertEqual(json.loads(base64.b64decode(val)),dict(fromDate="2026-12-20",toDate="2027-03-20",countryCode="SWE"))
    def test_subdivision_and_duplicates(self):
        records=[card(DAY,"Start"),card(END,"End"),card(date(2027,1,1),"Mid"),card(DAY,"Non-Swedish","Oslo, Norway")]
        requests=[]
        def read(a,b):
            requests.append((a,b))
            if a==DAY and b==END:return [records[2]],True
            return [x for x in records if a<=rb.us_dates(x["date"])[0]<=b],False
        found,n,partial=rb.roster_collect(read,DAY)
        self.assertEqual([x[0]["name"] for x in found],["Start","Mid","End"])
        self.assertEqual(n,3);self.assertFalse(partial)
        self.assertEqual(requests[1][1].toordinal()+1,requests[2][0].toordinal())
    def test_limit_is_reported(self):
        found,n,partial=rb.roster_collect(lambda a,b:([card(DAY)],True),DAY,limit=1)
        self.assertEqual(n,1);self.assertTrue(partial);self.assertEqual(len(found),1)
    def test_diagnostics_no_secrets(self):
        d=rb.BrowserDiagnostics()
        req=SimpleNamespace(resource_type="xhr",url="https://example.test/?secret=abc",method="POST",failure="net::ERR_CONNECTION_RESET")
        d.blocked(req,"metod");d.failed(req)
        d.response(SimpleNamespace(request=req,status=429))
        self.assertNotIn("secret",d.suffix())
        with self.assertRaisesRegex(wc.ImportErrorDetail,"429"):d.check()
    def test_robots_before_navigation(self):
        deny=RobotFileParser();deny.parse(["User-agent: *","Disallow: /public/competitions"])
        with self.assertRaisesRegex(wc.ImportErrorDetail,"robots.txt"):
            rb.roster_read_list(None,SimpleNamespace(robot=deny),DAY,END,rb.BrowserDiagnostics())
    def test_mock_list_success(self):
        p=MagicMock()
        p.goto.return_value.status=200
        p.get_by_role.return_value.count.return_value=0
        p.locator.return_value.evaluate_all.return_value=[card(DAY)]
        p.locator.return_value.inner_text.return_value="Search results"
        found,paged=rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics())
        self.assertEqual(found,[card(DAY)]);self.assertFalse(paged)
        self.assertEqual(p.goto.call_args.args[0],rb.roster_list_url(DAY,END))
        self.assertEqual(p.wait_for_function.call_args.kwargs["arg"],[DAY.isoformat(),END.isoformat()])
    def test_mock_empty_requires_explicit_message(self):
        p=MagicMock();p.goto.return_value.status=200
        p.get_by_role.return_value.count.return_value=0
        p.locator.return_value.evaluate_all.return_value=[]
        p.get_by_text.return_value.is_visible.return_value=True
        self.assertEqual(rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics()),([],False))
        p.get_by_text.return_value.is_visible.return_value=False
        with self.assertRaisesRegex(wc.ImportErrorDetail,"bekräftat tomt"):
            rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics())
    def test_mock_timeout_reports_stage(self):
        p=MagicMock();p.goto.return_value.status=200
        p.get_by_role.return_value.count.return_value=0
        p.wait_for_function.side_effect=TimeoutError()
        d=rb.BrowserDiagnostics();d.add("blockerad POST xhr (metod)")
        with self.assertRaisesRegex(wc.ImportErrorDetail,"sökfilter.*blockerad POST"):
            rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,d)
    def test_incomplete_program_preserves_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(server,"DB",tmp+"/test.sqlite3"):
                server.init()
                item=dict(name="Roster test",date=DAY.isoformat(),code="123",url="https://meets.rosterathletics.com/public/competitions/details?id=123",meta={"issue":"","city":"Göteborg","countryShort":"SWE"},classes=[{"name":"MS","events":[{"name":"60m","fee":100}]}])
                with server.connect() as c:
                    self.assertEqual(wc.save_item(c,wc.SOURCES["roster"],item),"added")
                    self.assertEqual(wc.save_item(c,wc.SOURCES["roster"],dict(item,classes=[],meta={"program_incomplete":True})),"skipped")
                    row=c.execute("SELECT classes FROM competitions WHERE external_code='123'").fetchone()
                    self.assertEqual(json.loads(row["classes"]),item["classes"])

# Browser test runs only against an entirely local simulated HTTP response, never Roster.
class RenderedFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:raise unittest.SkipTest("Playwright not installed")
        cls.pw=sync_playwright().start()
        path=shutil.which("chromium")
        try:cls.browser=cls.pw.chromium.launch(headless=True)
        except Exception:
            try:cls.browser=cls.pw.chromium.launch(headless=True,executable_path=path)
            except Exception:
                cls.pw.stop();raise unittest.SkipTest("Chromium executable unavailable")
    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop()
    def run_fixture(self,content):
        page=self.browser.new_page()
        page.route("**/*",lambda r:r.fulfill(status=200,content_type="text/html",body=content))
        try:return rb.roster_read_list(page,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics())
        finally:page.close()
    def shell(self,content):
        return """<html><body><input placeholder="Country" value="Sweden"><input placeholder="From date" value="12/20/2026"><input placeholder="To date" value="03/20/2027"><div>Search results</div><div id="results"></div><script>setTimeout(()=>{document.getElementById('results').innerHTML="""+json.dumps(content)+"""},100)</script></body></html>"""
    def test_rendered_cards_and_cancelled(self):
        cards="""<rs-public-meeting-browser-item><div class="date-time">01/03/2027, 6:30 PM</div><div class="meeting-name">Vikt 1</div><div class="country">Sävedalen, Sweden</div></rs-public-meeting-browser-item><rs-public-meeting-browser-item>CANCELED<div class="date-time">01/04/2027</div><div class="meeting-name">Test</div><div class="country">Göteborg, Sweden</div></rs-public-meeting-browser-item>"""
        found,paged=self.run_fixture(self.shell(cards))
        self.assertFalse(paged);self.assertEqual(len(found),2)
        self.assertEqual([c["name"] for c in rb.roster_cards(found,DAY)],["Vikt 1"])
    def test_explicit_empty_is_success(self):
        self.assertEqual(self.run_fixture(self.shell("<div>No competitions match your search criteria</div>")),([],False))
    def test_missing_result_is_error(self):
        with patch.object(rb,"ROSTER_TIMEOUT",500):
            with self.assertRaisesRegex(wc.ImportErrorDetail,"sökresultat"):
                self.run_fixture(self.shell("<div>Loading...</div>"))

if __name__=="__main__":unittest.main()
