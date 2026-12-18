"""The judge screen must show a verdict or refuse with a reason. Never invent one."""
import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from asli import web

BRAND = "https://asterfrost.test/products/af-h100"
TRAP = "https://frost-flash.test/products/af-h100"
THIN = "https://winter-board.test/products/af-h100"


class AnswerTest(unittest.TestCase):
    def test_empty_paste_is_refused(self):
        for payload in ({}, {"url": ""}, {"url": "   "}, {"url": None}, {"url": 7}):
            reply = web.answer(payload)
            self.assertFalse(reply["ok"])
            self.assertNotIn("result", reply)

    def test_offline_unknown_link_is_refused_not_judged(self):
        reply = web.answer({"url": "https://example.com/products/thing"})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["title"], "This build runs offline.")
        self.assertIn("--live", reply["hint"])
        self.assertNotIn("result", reply)

    def test_offline_fixtures_are_judged(self):
        for url, verdict in ((BRAND, "no_strong_flags"), (TRAP, "strong_flags"), (THIN, "insufficient_evidence")):
            reply = web.answer({"url": url})
            self.assertTrue(reply["ok"], url)
            self.assertEqual(reply["result"]["verdict"], verdict)

    def test_schemeless_paste_matches_a_bundled_page(self):
        reply = web.answer({"url": "frost-flash.test/products/af-h100"})
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["result"]["verdict"], "strong_flags")

    def test_checkout_url_is_refused_before_any_fetch(self):
        reply = web.answer({"url": "https://example.com/checkout/step-2"})
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["title"], "That link can't be checked.")
        self.assertIn("Checkout or payment", reply["message"])

    def test_private_and_non_http_links_are_refused_offline_too(self):
        for url in ("http://127.0.0.1/product", "file:///etc/passwd", "http://localhost:8080/x"):
            reply = web.answer({"url": url})
            self.assertFalse(reply["ok"], url)
            self.assertEqual(reply["title"], "That link can't be checked.")

    def test_demo_list_names_bundled_pages_only(self):
        listing = web.demo_list()
        self.assertTrue(listing["ok"])
        self.assertEqual([d["url"] for d in listing["demos"]], [BRAND, TRAP, THIN])
        self.assertIn(".test", listing["note"])


class ScreenHTTPTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original_log = web.Screen.log_message
        web.Screen.log_message = lambda *args, **kwargs: None
        web.Screen.live = False
        web.Screen.state = None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), web.Screen)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        web.Screen.log_message = cls.original_log

    def call(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def post(self, payload):
        return self.call("POST", "/api/check", json.dumps(payload), {"content-type": "application/json"})

    def test_screen_is_served_with_its_own_assets(self):
        status, headers, body = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["content-type"])
        text = body.decode()
        self.assertIn("Asli", text)
        self.assertIn("/api/check", text)
        self.assertNotIn("http://", text.replace("http://127.0.0.1", ""))
        self.assertIn("default-src 'none'", headers["content-security-policy"])

    def test_check_endpoint_returns_a_verdict(self):
        status, _, body = self.post({"url": TRAP})
        self.assertEqual(status, 200)
        reply = json.loads(body)
        self.assertTrue(reply["ok"])
        self.assertEqual(reply["result"]["verdict"], "strong_flags")
        self.assertEqual(sorted(reply["result"]["flagged"]), ["checkout_host", "domain_age", "price_gap"])

    def test_check_endpoint_refuses_offline_link(self):
        status, _, body = self.post({"url": "https://example.com/p/1"})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["ok"])

    def test_bad_bodies_are_rejected(self):
        status, _, _ = self.call("POST", "/api/check", "{not json", {"content-type": "application/json"})
        self.assertEqual(status, 400)
        status, _, _ = self.post(["not", "an", "object"])
        self.assertEqual(status, 400)
        status, _, _ = self.call("POST", "/api/check", "x" * 9000, {"content-type": "application/json"})
        self.assertEqual(status, 400)

    def test_unknown_paths_and_methods(self):
        self.assertEqual(self.call("GET", "/api/check")[0], 404)
        self.assertEqual(self.call("GET", "/../asli/engine.py")[0], 404)
        self.assertEqual(self.call("POST", "/api/demo", "{}")[0], 404)


if __name__ == "__main__":
    unittest.main()
