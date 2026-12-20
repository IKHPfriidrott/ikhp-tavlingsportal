"""Regression cases for transient empty Roster lists and meetings without Events."""
import json,tempfile,unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from playwright.sync_api import TimeoutError as PlaywrightTimeout
import webcalendar_browser as rb
import webcalendar as wc
import server
from test_v25 import robot,card,DAY,END

class RosterRegressions(unittest.TestCase):
    def list_page(self):
        p=MagicMock()
        p.goto.return_value.status=200
        p.get_by_role.return_value.count.return_value=0
        p.get_by_text.return_value.is_visible.return_value=True
        p.locator.return_value.count.return_value=0
        p.locator.return_value.inner_text.return_value="Search results"
        return p
    def test_transient_no_results_waits_for_cards(self):
        p=self.list_page()
        found=[card(date(2027,1,3),"Vikt 1"),card(date(2027,1,31),"Vikt 2"),card(date(2027,2,27),"MAIK Indoor"),card(date(2027,2,28),"Vikt 3")]
        p.locator.return_value.evaluate_all.return_value=found
        cards,paged=rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics())
        self.assertEqual(len(cards),4);self.assertFalse(paged)
        p.locator.return_value.first.wait_for.assert_called_with(timeout=rb.ROSTER_EMPTY_GRACE)
    def test_real_empty_waits_and_is_not_error(self):
        p=self.list_page()
        p.locator.return_value.first.wait_for.side_effect=PlaywrightTimeout("no cards")
        p.locator.return_value.evaluate_all.return_value=[]
        self.assertEqual(rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,rb.BrowserDiagnostics()),([],False))
    def test_empty_with_failed_data_request_is_inconclusive(self):
        p=self.list_page()
        p.locator.return_value.first.wait_for.side_effect=PlaywrightTimeout("no cards")
        p.locator.return_value.evaluate_all.return_value=[]
        d=rb.BrowserDiagnostics();d.add("blockerad POST xhr (metod)")
        with self.assertRaisesRegex(wc.ImportErrorDetail,"kan inte verifiera noll träffar"):
            rb.roster_read_list(p,SimpleNamespace(robot=robot()),DAY,END,d)
    def detail_page(self,has_events=False):
        p=MagicMock()
        p.url="https://meets.rosterathletics.com/public/competitions/details/about?id=30278"
        events=MagicMock();events.count.return_value=int(has_events)
        events.first.is_visible.return_value=True;events.first.is_enabled.return_value=True
        about=MagicMock()
        p.get_by_role.side_effect=lambda *a,**kw:events if kw["name"]=="Events" else about
        p.locator.return_value.inner_text.return_value="Vikt 1\nDATE & TIME\n01/03/2027, 6:30 PM\nORGANIZER\nSävedalens AIK"
        p.locator.return_value.first.locator.return_value.evaluate_all.return_value=[["NAME","GENDER","AGE GROUP","PRICE","DAY"],["60m","Women","Senior","SEK 100","01/03/2027"]]
        return p
    def test_about_without_events_still_importable(self):
        p=self.detail_page()
        c=rb.roster_cards([card(date(2027,1,3),"Vikt 1","Sävedalen, Sweden")],DAY)[0]
        item,issue=rb.roster_read_details(p,c,rb.BrowserDiagnostics())
        self.assertEqual(issue,"saknas");self.assertEqual(item["code"],"30278")
        self.assertEqual(item["classes"],[]);self.assertEqual(item["meta"]["organizer"],"Sävedalens AIK")
        self.assertTrue(item["meta"]["program_incomplete"])
        self.assertIsNone(item["meta"]["lastOrdinaryEntry"])
        # Real SQLite integration: a proposal lacking Events is kept, not lost.
        with tempfile.TemporaryDirectory() as tmp,patch.object(server,"DB",tmp+"/test.sqlite3"):
            server.init()
            with patch.object(rb,"roster_items",return_value=([item],["1 tävlingskort"],0)):
                client=MagicMock()
                self.assertEqual(wc.sync(server.connect,"roster",client,DAY)["added"],1)
                self.assertEqual(wc.sync(server.connect,"roster",client,DAY)["skipped"],1)
                self.assertIn("befintlig, program saknas",wc.STATE["roster"]["message"])
            with server.connect() as db:
                row=db.execute("SELECT * FROM competitions WHERE external_code='30278'").fetchone()
                self.assertEqual(row["source"],"Roster Athletics (webb)");self.assertFalse(row["published"])
                self.assertEqual(json.loads(row["classes"]),[])
    def test_events_are_still_imported_when_available(self):
        p=self.detail_page(True)
        c=rb.roster_cards([card(date(2027,1,3))],DAY)[0]
        item,issue=rb.roster_read_details(p,c,rb.BrowserDiagnostics())
        self.assertEqual(issue,"");self.assertEqual(item["classes"][0]["name"],"KS")
        self.assertEqual(item["classes"][0]["events"][0]["source_price"],100)
        self.assertIsNone(item["classes"][0]["events"][0]["fee"])

if __name__=="__main__":unittest.main()
