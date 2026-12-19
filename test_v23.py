"""Regression cases for actual observed card and event-table structures."""
import unittest
from datetime import date
from urllib.error import HTTPError
from unittest.mock import patch
import webcalendar as wc
from webcalendar_browser import roster_cards,roster_classes,roster_deadline
DAY=date(2026,12,19)

class Regressions(unittest.TestCase):
    def test_track_real_card_structure_and_year(self):
        html="""<h5>Upcoming competitons</h5><a href="/Home/Competition?comp=754"><div class="card upcoming-banner"><h5>Decembertest</h5><div>Tuesday 22 December</div><div>Göteborg</div></div></a>
        <a href="/Home/Competition?comp=751"><div class="card upcoming-banner"><h5>Januaritest</h5><div>08–10 Jan</div><div>Huddinge</div><span>Enter latest: Friday 1 Jan</span></div></a>
        <h5>Passed competitions</h5><table><tr><td>26-12-05</td><td><a href="/Home/Competition?comp=739">Gammal tävling</a></td></tr></table>"""
        self.assertEqual(wc.track_list(html,DAY),{"754":("Decembertest",date(2026,12,22)),"751":("Januaritest",date(2027,1,8))})
    def test_wa_rendered_card(self):
        h="""<h5><i></i>Kommande tävlingar</h5><div class="bs-callout-orange"><h6>Testkast - Västerås</h6><div><i></i>2026-12-31</div><div>Länkar <span> • <a href="https://example.org/invite">Inbjudan</a></span></div><div>Testarena • <a href="/entrylist/916">Deltagarlista</a></div><div>Senast 2026-12-28 • <a href="javascript:void(0)">Anmälan</a> • <a href="/regeditrequest/916">Avanmälan</a></div></div><h5>Senaste resultaten</h5>"""
        r=wc.wa_list(h,DAY)[0]
        self.assertEqual(r["code"],"916")
        self.assertEqual(r["meta"]["urlEntry"],"https://webathletics.se/registration/916")
        self.assertEqual(r["meta"]["lastOrdinaryEntry"],"2026-12-28 23:59:59")
    def test_roster_country_dates_and_price(self):
        cards=[{"name":"Test","country":"Göteborg, Sweden","date":"02/27/2027, 9:30 AM - 02/28/2027, 5:30 PM","cancelled":False},{"name":"Foreign","country":"Oslo, Norway","date":"02/27/2027","cancelled":False},{"name":"Cancelled","country":"Sweden","date":"02/27/2027","cancelled":True}]
        self.assertEqual(len(roster_cards(cards,DAY)),1)
        self.assertEqual(roster_deadline("02/17/2027, 11:59 PM"),"2027-02-17 23:59:00")
        rows=[["NAME","GENDER","AGE GROUP","REGISTRATION","PRICE","DAY"],["60m","Women","Senior","Open","SEK 0","02/28/2027"],["High Jump","Men","U18","Open","SEK 120","02/27/2027"],["4x200m","Women","13 years","Open","SEK 0","02/28/2027"]]
        cl=roster_classes(rows)
        self.assertEqual([x["name"] for x in cl],["KS","P17"])
        self.assertIsNone(cl[0]["events"][0]["fee"])
        self.assertEqual(cl[1]["events"][0]["source_price"],120)
        self.assertEqual(cl[1]["events"][0]["day"],"2027-02-27")
    def test_diagnostics(self):
        client=wc.PublicClient("webathletics")
        with patch.object(client,"raw",side_effect=HTTPError("https://webathletics.se/robots.txt",403,"Forbidden",{},None)):
            with self.assertRaisesRegex(wc.ImportErrorDetail,"robots.txt: HTTP 403"):client.get(wc.BASES["webathletics"])
    def test_redirect_policy(self):
        from urllib.request import Request
        handler=wc.SameSiteRedirect(("webathletics.se","www.webathletics.se"))
        with self.assertRaises(wc.ImportErrorDetail):handler.redirect_request(Request("https://webathletics.se/"),None,302,"",{},"http://127.0.0.1/")
if __name__=="__main__":unittest.main()
