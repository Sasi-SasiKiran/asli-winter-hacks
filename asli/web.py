"""Judge-facing screen: one local page, no third-party assets, no install.

The screen is a thin shell over the same engine the CLI uses. It never invents a
verdict: a link it has no evidence for is refused on screen with the reason.
"""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .engine import say
from .fetch import FetchError, product_shape
from .local import fixture_index, handler, read_json

SCREEN = Path(__file__).resolve().parent / "screen.html"
MAX_REQUEST = 8_192
DEFAULT_PORT = 8000
DEMO_NOTE = " These pages are invented; their domains use .test."
DEMO_ORDER = ("brand-store", "flash-trap", "thin-listing")


def demo_list():
    demos = []
    index = fixture_index()
    for url, directory in index.items():
        if directory.name not in DEMO_ORDER:
            continue
        demos.append({"url": url, "host": url.split("//", 1)[-1].split("/", 1)[0],
                      "order": DEMO_ORDER.index(directory.name)})
    demos.sort(key=lambda item: item["order"])
    for demo in demos:
        demo.pop("order")
    return {"ok": True, "demos": demos, "note": DEMO_NOTE.strip()}


def normalize(url):
    if not isinstance(url, str):
        raise ValueError("Paste a product link first.")
    url = url.strip().strip("<>").strip()
    if not url:
        raise ValueError("Paste a product link first.")
    if "://" not in url:
        url = "https://" + url
    return url


def refusal(title, message, hint=None):
    answer = {"ok": False, "title": title, "message": message}
    if hint:
        answer["hint"] = hint
    return answer


def answer(payload, *, live=False, state=None):
    """Return a verdict or an honest refusal for one pasted link."""
    try:
        url = normalize(payload.get("url"))
    except ValueError as exc:
        return refusal("Paste a link first.", str(exc))

    # Grammar and checkout markers are checked offline too: a pasted payment or
    # malformed link gets the reason it was refused, not a vague offline message.
    try:
        product_shape(url)
    except FetchError as exc:
        return refusal("That link can't be checked.", say(exc, 220))

    if not live:
        index = fixture_index()
        if url not in index:
            return refusal(
                "This build runs offline.",
                "It has no saved evidence for that link, so it will not show a verdict for it. "
                "Only the bundled demo pages can be judged without a network request.",
                "python -m asli --serve --live",
            )
    try:
        result = handler({"url": url, "live": live}, state=state)
    except FetchError as exc:
        return refusal("That link can't be checked.", say(exc, 220))
    except ValueError as exc:
        return refusal("That link can't be checked.", say(exc, 220))
    except (OSError, RecursionError):
        return refusal("The check did not finish.",
                       "The local request failed before a result was produced. Nothing was concluded.")
    return {"ok": True, "result": result}


class Screen(BaseHTTPRequestHandler):
    server_version = "Asli"
    sys_version = ""
    live = False
    state = None

    def log_message(self, fmt, *args):
        # Keep query strings out of the console, matching the state directory.
        path = self.path.split("?", 1)[0]
        print(f"{self.address_string()} {self.command} {path} {args[1] if len(args) > 1 else ''}".rstrip())

    def send(self, status, body, kind="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(data)))
        self.send_header("cache-control", "no-store")
        self.send_header("x-content-type-options", "nosniff")
        self.send_header("referrer-policy", "no-referrer")
        self.send_header("content-security-policy",
                         "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, status, payload):
        self.send(status, json.dumps(payload, ensure_ascii=True))

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            try:
                page = SCREEN.read_bytes()
            except OSError:
                self.send_json(500, {"ok": False, "message": "The screen file is missing."})
                return
            self.send(200, page, "text/html; charset=utf-8")
        elif path == "/api/demo":
            self.send_json(200, demo_list())
        elif path == "/favicon.ico":
            self.send(204, b"", "image/x-icon")
        else:
            self.send_json(404, {"ok": False, "message": "Not found."})

    def do_POST(self):
        if self.path.split("?", 1)[0] != "/api/check":
            self.send_json(404, {"ok": False, "message": "Not found."})
            return
        try:
            length = int(self.headers.get("content-length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_REQUEST:
            self.send_json(400, refusal("That request was too large.", "Paste one product link."))
            return
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, OSError):
            self.send_json(400, refusal("That request could not be read.", "Reload the page and try again."))
            return
        if not isinstance(payload, dict):
            self.send_json(400, refusal("That request could not be read.", "Reload the page and try again."))
            return
        self.send_json(200, answer(payload, live=self.live, state=self.state))


def serve(port=DEFAULT_PORT, *, live=False, state=None, host="127.0.0.1"):
    Screen.live = bool(live)
    Screen.state = state
    httpd = ThreadingHTTPServer((host, port), Screen)
    mode = "live fetch enabled" if live else "offline, bundled pages only"
    print(f"Asli screen on http://{host}:{httpd.server_address[1]} ({mode}). Ctrl-C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        httpd.server_close()
