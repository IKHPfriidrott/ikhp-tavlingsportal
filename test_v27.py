"""Diagnostic-only regression tests: POST remains blocked."""
import unittest
from types import SimpleNamespace
import webcalendar_browser as rb

class Diagnostics(unittest.TestCase):
    def req(self,url,method="POST",resource_type="xhr"):
        return SimpleNamespace(url=url,method=method,resource_type=resource_type)
    def test_public_endpoint_without_query_or_fragment(self):
        d=rb.BrowserDiagnostics()
        d.blocked(self.req("https://api.example.rosterathletics.com/public/meeting/search?private=SECRET#hidden"),"metod")
        self.assertIn("https://api.example.rosterathletics.com/public/meeting/search",d.suffix())
        self.assertNotIn("SECRET",d.suffix());self.assertNotIn("private",d.suffix());self.assertNotIn("hidden",d.suffix())
    def test_external_only_host(self):
        d=rb.BrowserDiagnostics()
        d.blocked(self.req("https://accounts.google.com/gsi/client?secret=abc","GET","script"),"extern värd")
        self.assertIn("accounts.google.com",d.suffix())
        self.assertNotIn("/gsi/client",d.suffix());self.assertNotIn("secret",d.suffix())
    def test_redact_credentials_and_identifiers(self):
        for url in ("https://user:password@meets.rosterathletics.com/api/x","https://meets.rosterathletics.com/api/123456789?token=abc","https://meets.rosterathletics.com/api/abc%20xyz","https://meets.rosterathletics.com/api/"+"a"*60):
            target=rb.diagnostic_target(url)
            for value in ("password","123456789","token","abc%20xyz","a"*60):self.assertNotIn(value,target)
    def test_post_diagnostics_prioritized(self):
        d=rb.BrowserDiagnostics()
        for i in range(10):d.add("other "+str(i))
        d.blocked(self.req("https://meets.rosterathletics.com/api/meetings/search"),"metod")
        self.assertIn("https://meets.rosterathletics.com/api/meetings/search",d.suffix())
        self.assertEqual(len(d.messages),10)

if __name__=="__main__":unittest.main()
