"""Bounded public-web reads. This module never executes page content."""
import http.client
import io
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import unquote, urljoin, urlsplit


class FetchError(Exception):
    pass


HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
# Used to reject obvious checkout/payment entrypoints, not to infer page content.
CHECKOUT = re.compile(r"(?:^|[^a-z0-9])(?:checkouts?|payments?|pay|billing|cart|basket|buy-now|place-order)(?:$|[^a-z0-9])", re.I)
PAYMENT_HOSTS = frozenset({"checkout.stripe.com", "www.paypal.com", "paypal.com", "checkout.razorpay.com"})
REDIRECTS = {301, 302, 303, 307, 308}
MAX_BODY = 1_048_576
MAX_OVERHEAD = 65_536
TIME_BUDGET_S = 8
NAT_RANGES = tuple(map(ipaddress.ip_network, ("64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16")))


def public_shape(url):
    """Parse a narrow URL grammar; DNS safety is checked separately at dial time."""
    if not isinstance(url, str) or len(url) > 4096 or not url or any(ord(c) < 33 or ord(c) > 126 or c == "\\" for c in url):
        raise FetchError("Use an ASCII HTTP(S) URL without spaces or control characters.")
    try:
        p = urlsplit(url)
        host = p.hostname or ""
        port = 443 if p.scheme == "https" else 80
        if p.scheme not in {"http", "https"} or p.username is not None or p.password is not None or p.port not in {None, port}:
            raise FetchError("Only HTTP(S), default ports, and URLs without credentials are allowed.")
        if p.netloc.lower() not in {host, f"{host}:{port}"}:
            raise FetchError("Invalid host or port syntax.")
    except ValueError as exc:
        raise FetchError("Invalid URL.") from exc
    if (len(host) > 253 or "." not in host or not all(HOST_LABEL.fullmatch(x) for x in host.split("."))
            or not host.split(".")[-1][0].isalpha() or host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa"))):
        raise FetchError("A public DNS hostname is required; IP literals are not accepted.")
    return p, host, port


def checkout_hint(value):
    decoded = value
    for _ in range(3):
        decoded = unquote(decoded)
    return bool(CHECKOUT.search(decoded))


def product_shape(url):
    p, host, port = public_shape(url)
    if host in PAYMENT_HOSTS or any(checkout_hint(s) for s in (*host.split(".")[:-1], p.path, p.query)):
        raise FetchError("Checkout or payment URLs are not fetched. Paste the product page instead.")
    return p, host, port


def is_public(ip):
    return (ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local)
            and not (ip.version == 6 and (ip.ipv4_mapped is not None or ip.is_site_local or any(ip in net for net in NAT_RANGES))))


def remaining(deadline):
    delta = deadline - time.monotonic()
    if delta <= 0:
        raise FetchError("Network time limit reached.")
    return delta


def resolve(host, port, deadline):
    # The system DNS resolver has no per-call deadline. One background worker is
    # enough for this serial CLI, and it cannot initiate an HTTP connection.
    answer = queue.Queue(maxsize=1)

    def lookup():
        try:
            answer.put(socket.getaddrinfo(host + ".", port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP))
        except OSError as exc:
            answer.put(exc)

    threading.Thread(target=lookup, daemon=True).start()
    try:
        result = answer.get(timeout=remaining(deadline))
    except queue.Empty as exc:
        raise FetchError("DNS time limit reached.") from exc
    if isinstance(result, OSError) or not result:
        raise FetchError("Could not resolve the public hostname.")
    ips = tuple(dict.fromkeys(ipaddress.ip_address(row[4][0]) for row in result))
    if not all(is_public(ip) and getattr(ip, "scope_id", None) is None for ip in ips):
        raise FetchError("A DNS answer was outside allowed public address ranges.")
    return ips


class DeadlineReader(io.RawIOBase):
    def __init__(self, sock, deadline):
        self.sock, self.deadline = sock, deadline
        self.budget = MAX_BODY + MAX_OVERHEAD + 1

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.budget <= 0:
            raise FetchError("Response wire-size limit reached.")
        self.sock.settimeout(remaining(self.deadline))
        n = self.sock.recv_into(memoryview(buffer)[:self.budget])
        self.budget -= n
        return n


class ResponseSocket:
    def __init__(self, sock, deadline):
        self.sock, self.deadline = sock, deadline

    def makefile(self, mode):
        return io.BufferedReader(DeadlineReader(self.sock, self.deadline))


def get_once(url, purpose, deadline):
    """GET from a validated IP; the TCP dial does not resolve the hostname again."""
    p, host, port = product_shape(url) if purpose == "product" else public_shape(url)
    target = p.path or "/"
    if target.startswith("//"):
        raise FetchError("Ambiguous request path.")
    ip = resolve(host, port, deadline)[0]
    address = (str(ip), port, 0, 0) if ip.version == 6 else (str(ip), port)
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    reader = None
    stream = socket.socket(family, socket.SOCK_STREAM)
    try:
        stream.settimeout(remaining(deadline))
        stream.connect(address)
        if p.scheme == "https":
            stream.settimeout(remaining(deadline))
            stream = ssl.create_default_context().wrap_socket(stream, server_hostname=host)
        if p.query:
            target += "?" + p.query
        accept = "text/html, application/xhtml+xml" if purpose == "product" else "application/rdap+json, application/json"
        stream.settimeout(remaining(deadline))
        stream.sendall((f"GET {target} HTTP/1.1\r\nHost: {host}\r\nAccept: {accept}\r\n"
                        "Accept-Encoding: identity\r\nConnection: close\r\nUser-Agent: AsliLocal/0.1\r\n\r\n").encode("ascii"))
        reader = http.client.HTTPResponse(ResponseSocket(stream, deadline))
        reader.begin()
        if reader.status in REDIRECTS:
            locations = reader.headers.get_all("Location") or []
            return reader.status, locations[0] if len(locations) == 1 else None, b""
        if reader.status != 200:
            raise FetchError(f"Server returned HTTP {reader.status}.")
        if reader.headers.get("Content-Encoding", "identity").lower().strip() != "identity":
            raise FetchError("Compressed responses are not accepted.")
        allowed = {"text/html", "application/xhtml+xml"} if purpose == "product" else {"application/json", "application/rdap+json"}
        if reader.headers.get_content_type() not in allowed:
            raise FetchError("Unexpected response type.")
        sizes = reader.headers.get_all("Content-Length") or []
        if (len(sizes) > 1 or (sizes and (not re.fullmatch(r"[0-9]{1,9}", sizes[0].strip())
                or int(sizes[0]) > MAX_BODY or reader.chunked))):
            raise FetchError("Invalid framing or response larger than 1 MiB.")
        data = reader.read(MAX_BODY + 1)
        if len(data) > MAX_BODY or (sizes and len(data) != int(sizes[0])):
            raise FetchError("Oversized or incomplete response.")
        return reader.status, None, data
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise FetchError("Failed to read a complete public-web response.") from exc
    finally:
        if reader is not None:
            reader.close()
        stream.close()


def fetch_product(url):
    status, _, data = get_once(url, "product", time.monotonic() + TIME_BUDGET_S)
    if status in REDIRECTS:
        raise FetchError("Product redirects are not followed. Use a direct product URL.")
    return data.decode("utf-8", "replace")


def fetch_rdap(domain):
    # rdap.org bootstraps registry discovery. Only same-domain HTTPS RDAP
    # endpoint redirects are eligible; every destination is resolved and pinned.
    _, canonical, _ = public_shape(f"https://{domain}/")
    url = f"https://rdap.org/domain/{canonical}"
    deadline = time.monotonic() + TIME_BUDGET_S
    for _ in range(3):
        status, location, data = get_once(url, "rdap", deadline)
        if status == 200:
            return data
        if not location or len(location) > 4096 or any(ord(c) < 33 or ord(c) > 126 or c == "\\" for c in location):
            break
        target = urljoin(url, location)
        p, dest, _ = public_shape(target)
        suffix = "/domain/" + canonical
        if (p.scheme != "https" or p.query or p.fragment or not p.path.lower().endswith(suffix)
                or dest in PAYMENT_HOSTS or checkout_hint(dest) or checkout_hint(p.path[:-len(suffix)])):
            break
        url = target
    raise FetchError("No permitted RDAP registry response.")
