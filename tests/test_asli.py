from datetime import date
import io
import ipaddress
import json
from pathlib import Path
import socket
import tempfile
import time
import unittest
from unittest.mock import patch

from asli import evaluate, fetch
from asli.domains import registrable
from asli.engine import assess, assess_report, price_signal
from asli.local import FIXTURES, handler, live
from asli.page import extract
from asli.state import LocalState


class FauxSocket:
    def __init__(self, wire):
        self.data = io.BytesIO(wire)
        self.dialed = []
        self.sent = b""
        self.closed = False

    def connect(self, address):
        self.dialed.append(address)

    def settimeout(self, timeout):
        self.timeout = timeout

    def sendall(self, buf):
        self.sent += buf

    def recv_into(self, buf):
        return self.data.readinto(buf)

    def close(self):
        self.closed = True


class FetchTests(unittest.TestCase):
    def test_reject_bad_input_before_dns(self):
        for url in ("file:///fixture", "http://127.0.0.1/", "http://[::1]/", "https://user@foo.test/", "https://foo.test:444/",
                    "https://foo.test/local\n", "https://foo.test\\path", "https://foo.test/checkout",
                    "https://foo.test/%2563heckout", "https://foo.test/orders?to=payment", "https://www.paypal.com/start"):
            with self.subTest(url=url), patch.object(fetch, "resolve") as dns:
                with self.assertRaises(fetch.FetchError):
                    fetch.fetch_product(url)
                dns.assert_not_called()

    def test_public_address_policy(self):
        for value in ("127.0.0.1", "10.2.3.4", "192.168.0.1", "169.254.169.254", "100.100.1.1", "224.1.1.1", "::1",
                      "fc00::1", "fec0::1", "fe80::1", "::ffff:169.254.169.254", "64:ff9b::a00:1", "2002:0a00:0001::1"):
            with self.subTest(value=value):
                self.assertFalse(fetch.is_public(ipaddress.ip_address(value)))
        self.assertTrue(fetch.is_public(ipaddress.ip_address("93.184.216.34")))

    def test_block_mixed_dns_without_any_dial(self):
        rows = [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (addr, 80))
                for addr in ("93.184.216.34", "10.0.0.1")]
        with patch.object(fetch.socket, "getaddrinfo", return_value=rows), patch.object(fetch.socket, "socket") as dial:
            with self.assertRaisesRegex(fetch.FetchError, "outside allowed"):
                fetch.fetch_product("http://store.test/item")
            dial.assert_not_called()

    def run_wire(self, response, url="http://shop.test/item"):
        mock_socket = FauxSocket(response)
        self.stream = mock_socket
        with patch.object(fetch, "resolve", return_value=(ipaddress.ip_address("93.184.216.34"),)) as lookup, \
                patch.object(fetch.socket, "socket", return_value=mock_socket), patch.object(fetch.socket, "getaddrinfo") as dns:
            try:
                return fetch.fetch_product(url)
            finally:
                lookup.assert_called_once()
                dns.assert_not_called()

    def test_dial_pinned_address_but_send_original_host(self):
        self.assertEqual(self.run_wire(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 4\r\n\r\npage", "http://shop.test/item?variant=2"), "page")
        self.assertEqual(self.stream.dialed, [("93.184.216.34", 80)])
        self.assertIn(b"GET /item?variant=2 HTTP/1.1\r\nHost: shop.test\r\n", self.stream.sent)
        self.assertTrue(self.stream.closed)

    def test_https_validates_original_hostname(self):
        response = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: 1\r\n\r\nx"
        with patch.object(fetch.ssl, "create_default_context") as tls:
            tls.return_value.wrap_socket.side_effect = lambda sock, server_hostname: sock
            self.assertEqual(self.run_wire(response, "https://shop.test/item"), "x")
            tls.return_value.wrap_socket.assert_called_once_with(self.stream, server_hostname="shop.test")

    def test_product_redirect_never_dials_target(self):
        for target in ("http://169.254.169.254/latest/", "https://other.test/checkout", "/another-product"):
            with self.subTest(target=target), self.assertRaisesRegex(fetch.FetchError, "redirects are not followed"):
                self.run_wire(f"HTTP/1.1 302 Found\r\nLocation: {target}\r\n\r\n".encode())
            self.assertEqual(len(self.stream.dialed), 1)

    def test_size_limits_declared_and_streamed(self):
        for header, body in ((b"Content-Length: 1048577\r\n", b""), (b"", b"x" * (fetch.MAX_BODY + 1)),
                             (b"Content-Encoding: gzip\r\n", b"test")):
            with self.subTest(header=header), self.assertRaises(fetch.FetchError):
                self.run_wire(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n" + header + b"\r\n" + body)

    def test_absolute_deadline_guards_body_and_headers(self):
        stream = FauxSocket(b"data")
        reader = fetch.DeadlineReader(stream, time.monotonic() - 1)
        with self.assertRaisesRegex(fetch.FetchError, "time limit"):
            reader.readinto(bytearray(8))

    def test_rdap_bootstrap_shape(self):
        with patch.object(fetch, "get_once", side_effect=[(302, "https://registry.test/rdap/v1/domain/shop.test", b""), (200, None, b"{}")]) as get:
            self.assertEqual(fetch.fetch_rdap("shop.test"), b"{}")
            self.assertEqual([c.args[0] for c in get.call_args_list], ["https://rdap.org/domain/shop.test", "https://registry.test/rdap/v1/domain/shop.test"])
        for location in ("https://127.0.0.1/domain/shop.test", "https://registry.test/domain/other.test", "http://registry.test/domain/shop.test", "https://checkout.stripe.com/domain/shop.test"):
            with self.subTest(url=location), patch.object(fetch, "get_once", return_value=(302, location, b"")) as get:
                with self.assertRaises(fetch.FetchError):
                    fetch.fetch_rdap("shop.test")
                get.assert_called_once()


class EngineTests(unittest.TestCase):
    def test_synthetic_fixtures(self):
        expectations = {"brand-store": "no_strong_flags", "flash-trap": "strong_flags", "thin-listing": "insufficient_evidence"}
        for key, expected in expectations.items():
            with self.subTest(key=key):
                meta = json.loads((FIXTURES / key / "case.json").read_text())
                result = handler(meta)
                self.assertEqual(result["verdict"], expected)
                self.assertEqual(len(result["signals"]), 4)

    def test_public_suffix_separates_sibling_hosts_and_private_suffixes(self):
        self.assertEqual(registrable("store.example.co.uk"), "example.co.uk")
        self.assertEqual(registrable("store.github.io"), "store.github.io")
        self.assertEqual(registrable("store.github.io", icann_only=True), "github.io")
        self.assertEqual(registrable("a.b.ck"), "a.b.ck")
        self.assertEqual(registrable("a.www.ck"), "www.ck")

    def test_checkout_and_base_are_only_inspected(self):
        with patch("asli.fetch.get_once", side_effect=AssertionError("network")):
            result = extract('<base href="https://unrecognized.test/"><a href="complete">Checkout</a><img src="https://other.test/billing">', "https://shop.test/item")
        self.assertEqual(result["checkout_hosts"], ["unrecognized.test"])

    def test_exact_productgroup_variant_and_linked_entities(self):
        base = "https://store.test/item"
        group = {"@graph": [
            {"@type": "Brand", "@id": "#brand", "name": "Fictional Brand"},
            {"@type": "OnlineStore", "@id": "#seller", "name": "Fictional Shop"},
            {"@type": "ProductGroup", "brand": {"@id": "#brand"}, "hasVariant": [
                {"@type": "Product", "sku": "sku-1", "mpn": "mpn-1", "offers": {"url": "?v=1", "price": 100}},
                {"@type": "Product", "sku": "sku-2", "offers": {"url": "?v=2", "price": 90, "priceCurrency": "INR",
                    "itemCondition": "https://schema.org/NewCondition", "seller": {"@id": "#seller"}}},
            ]},
        ]}
        html = '<script type="application/ld+json">' + json.dumps(group) + '</script>'
        chosen = extract(html, base + '?v=2')
        self.assertEqual((chosen["sku"], chosen["mpn"], chosen["price"]), ("sku-2", None, 90))
        self.assertEqual((chosen["brand"], chosen["seller"], chosen["seller_field"]),
                         ("Fictional Brand", "Fictional Shop", "Offer.seller"))
        self.assertTrue(extract(html, base)["multiple_products"])
        self.assertIsNone(extract(html, base)["price"])

    def test_unrelated_names_are_context_not_proof(self):
        html = '<script type="application/ld+json">{"@type":"Product","brand":"Aster","offers":{"seller":{"name":"Dist Retail"}}}</script>'
        verdict = assess("https://store.test/item", date(2026, 12, 17), html=html)
        self.assertEqual(verdict["signals"][1]["state"], "context")
        self.assertEqual(verdict["flagged"], [])

    def test_price_only_flags_strictly_beyond_threshold(self):
        page = {"price": "55", "mpn": "X", "brand": "Aster", "condition": "new", "currency": "INR"}
        quotes = [{**page, "price": "100", "merchant_host": host} for host in ("a.test", "b.test")]
        self.assertEqual(price_signal("store.test", page, quotes)["state"], "observed")
        self.assertEqual(price_signal("store.test", {**page, "price": "54.99"}, quotes)["state"], "flag")
        quotes[1]["condition"] = "used"
        self.assertEqual(price_signal("store.test", page, quotes)["state"], "unknown")
        self.assertEqual(price_signal("store.test", {**page, "price": "NaN"}, quotes)["state"], "unknown")

    def test_incorrect_rdap_subject_and_future_dates_do_not_count(self):
        rdap = {"ldhName": "other.test", "events": [{"eventAction": "registration", "eventDate": "2026-12-01"}]}
        url, as_of = "https://shop.test/x", date(2026, 12, 17)
        for registrant, registered in (("other.test", "2026-12-01"), ("shop.test", "2026-12-30")):
            rdap["ldhName"] = registrant
            rdap["events"][0]["eventDate"] = registered
            self.assertEqual(assess(url, as_of, rdap=rdap)["signals"][0]["state"], "unknown")

    def test_report_provenance_does_not_forge_rdap(self):
        report = {"registered_on": "2026-12-01", "checkout_hosts": ["external.test"]}
        result = assess_report("https://store.test/item", date(2026, 12, 17), report)
        self.assertEqual(result["source"], "reported")
        self.assertTrue(result["signals"][0]["evidence"].startswith("The report lists"))
        self.assertEqual(result["verdict"], "strong_flags")

    def test_missing_checks_do_not_veto_partial_evidence(self):
        url, as_of = "https://shop.test/x", date(2026, 12, 17)
        old = {"ldhName": "shop.test", "events": [{"eventAction": "registration", "eventDate": "2000-01-01"}]}
        fresh = {"ldhName": "shop.test", "events": [{"eventAction": "registration", "eventDate": "2026-12-01"}]}
        just_a_date = assess(url, as_of, rdap=old)
        partial = assess(url, as_of, rdap=old, html='<a href="/checkout">Checkout</a>')
        one_flag = assess(url, as_of, rdap=fresh)
        self.assertEqual(just_a_date["verdict"], "insufficient_evidence")
        self.assertEqual(partial["verdict"], "no_strong_flags")
        self.assertEqual(partial["checked"], ["domain_age", "checkout_host"])
        self.assertEqual(partial["gaps"], ["seller_brand", "price_gap"])
        self.assertIn("missing evidence is not safety", partial["next_step"])
        self.assertEqual(one_flag["verdict"], "strong_flags")
        self.assertEqual(one_flag["flagged"], ["domain_age"])

    def test_eval_is_offline_and_separates_populations(self):
        with patch("asli.fetch.get_once", side_effect=AssertionError("network")):
            result = evaluate.evaluate(FIXTURES / "demo.csv")
        self.assertEqual(result["populations"]["observed"]["classified"], 2)
        self.assertEqual(result["populations"]["reported"]["states"]["strong_flags"], 1)
        self.assertNotIn("classified", result["populations"]["reported"])
        self.assertIsNone(result["cases"][3]["matched"])
        self.assertEqual(result["cases"][1]["predicted"], "trap")
        self.assertNotIn("https://frost-flash.test", json.dumps(result))

    def test_eval_does_not_read_outside_dataset(self):
        with tempfile.TemporaryDirectory() as temporary:
            csv_path = Path(temporary) / "cases.csv"
            csv_path.write_text("url,label,fixture_dir\nhttps://shop.test/item,trap,../\n")
            result = evaluate.evaluate(csv_path)
        self.assertEqual(result["cases"][0]["verdict"], "unscored")
        self.assertIn("leaves the CSV directory", result["cases"][0]["note"])

    def test_state_caches_live_results_without_page_urls_or_data(self):
        body = '<html>evidence only; this body should not be present in state</html>'
        with tempfile.TemporaryDirectory() as root, patch("asli.local.fetch_product", return_value=body) as acquire, \
                patch("asli.local.fetch_rdap", return_value=b"{}"):
            state = LocalState(root)
            url, today = "https://shop.test/item?secret=not-saved", date(2026, 12, 17)
            self.assertEqual(live(url, today, state=state)["cache"], "miss")
            self.assertEqual(live(url, today, state=state)["cache"], "hit")
            acquire.assert_called_once()
            files = list(state.snapshots.glob("*.json"))
            self.assertEqual(len(files), 1)
            self.assertNotIn("not-saved", files[0].read_text())
            self.assertNotIn(body, files[0].read_text())


if __name__ == "__main__":
    unittest.main()
