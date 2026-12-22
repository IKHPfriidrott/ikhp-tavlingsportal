"""The only permitted POST is the observed anonymous Roster calendar search."""
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
import webcalendar_browser as rb

class RosterRouting(unittest.TestCase):
    def req(self,url=rb.ROSTER_SEARCH_URL,method="POST",resource_type="xhr",frame_url=rb.ROSTER_LIST+"?filter=test",headers=None,body=b'{"countryCode":"SWE"}'):
        return SimpleNamespace(url=url,method=method,resource_type=resource_type,frame=SimpleNamespace(url=frame_url),all_headers=lambda:headers or {"origin":"https://meets.rosterathletics.com"},post_data_buffer=body)
    def test_exact_public_search(self):
        for kind in ("xhr","fetch"):
            self.assertTrue(rb.roster_search_request(self.req(resource_type=kind),"rosterathletics.com"))
    def test_other_post_targets_denied(self):
        for url in (rb.ROSTER_SESSION_URL,"https://api.meets.rosterathletics.com/api/registration","https://api.meets.rosterathletics.com/api/public/meeting/search/v2/extra",rb.ROSTER_SEARCH_URL+"?x=1",rb.ROSTER_SEARCH_URL.replace("https:","http:"),rb.ROSTER_SEARCH_URL.replace(".com",".com.evil.test"),rb.ROSTER_SEARCH_URL.replace("api.meets.","admin.")):
            self.assertFalse(rb.roster_search_request(self.req(url=url),"rosterathletics.com"),url)
    def test_wrong_context_denied(self):
        for url in ("https://evil.example/public/competitions","https://admin.rosterathletics.com/public/competitions",rb.ROSTER_LIST+"/details", "about:blank"):
            self.assertFalse(rb.roster_search_request(self.req(frame_url=url),"rosterathletics.com"),url)
        self.assertFalse(rb.roster_search_request(self.req(),"webathletics.se"))
        self.assertFalse(rb.roster_search_request(self.req(resource_type="document"),"rosterathletics.com"))
        self.assertFalse(rb.roster_search_request(self.req(method="PUT"),"rosterathletics.com"))
    def test_auth_and_abnormal_requests_denied(self):
        for headers in ({"authorization":"Bearer token"},{"proxy-authorization":"secret"},{"origin":"https://example.test"}):
            self.assertFalse(rb.roster_search_request(self.req(headers=headers),"rosterathletics.com"))
        for body in (None,b"",b"x"*32769):
            self.assertFalse(rb.roster_search_request(self.req(body=body),"rosterathletics.com"))
    def test_forward_response_no_redirects(self):
        r=MagicMock()
        r.fetch.return_value.status=200
        d=rb.BrowserDiagnostics(require_search_response=True)
        rb.forward_roster_search(r,d)
        r.fetch.assert_called_once_with(max_redirects=0,max_retries=0,timeout=30000)
        r.fulfill.assert_called_once_with(response=r.fetch.return_value)
        r.abort.assert_not_called()
        self.assertEqual(d.search_status,200)
        self.assertTrue(d.empty_confirmed())
    def test_redirect_is_never_fulfilled_or_retried(self):
        for code in (301,302,307,308):
            r=MagicMock();r.fetch.return_value.status=code
            d=rb.BrowserDiagnostics(require_search_response=True)
            rb.forward_roster_search(r,d)
            r.abort.assert_called_once();r.fulfill.assert_not_called()
            self.assertFalse(d.empty_confirmed())
    def test_actual_denial_not_bypassed(self):
        for code in (401,403,429,500):
            r=MagicMock();r.fetch.return_value.status=code
            d=rb.BrowserDiagnostics(require_search_response=True)
            rb.forward_roster_search(r,d)
            r.fetch.assert_called_once()
            self.assertFalse(d.empty_confirmed())
            if code in (403,429):self.assertEqual(d.denial,code)
    def test_optional_auth_does_not_make_zero_uncertain_if_search_succeeded(self):
        d=rb.BrowserDiagnostics(require_search_response=True)
        d.blocked(self.req(url=rb.ROSTER_SESSION_URL),"metod")
        self.assertFalse(d.empty_confirmed())
        d.response(SimpleNamespace(request=self.req(),status=200))
        self.assertTrue(d.empty_confirmed())
        self.assertEqual(d.search_successes,1)
        d.failed(SimpleNamespace(**vars(self.req()),failure="net::ERR_FAILED"))
        self.assertFalse(d.empty_confirmed())
        d.begin_list()
        self.assertFalse(d.empty_confirmed())
    def test_route_exception_is_failure(self):
        r=MagicMock();r.fetch.side_effect=TimeoutError()
        d=rb.BrowserDiagnostics(require_search_response=True)
        rb.forward_roster_search(r,d)
        self.assertFalse(d.empty_confirmed());r.abort.assert_called_once()

if __name__=="__main__":unittest.main()
