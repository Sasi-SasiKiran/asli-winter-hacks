"""Fixture and live entrypoints. Live comparisons are supplied, not scraped."""
from datetime import date
import json
from pathlib import Path

from .domains import registrable
from .engine import ENGINE_VERSION, assess, assess_report
from .fetch import MAX_BODY, FetchError, fetch_product, fetch_rdap, product_shape
from .state import key_for

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"


def read_text(path):
    with Path(path).open("rb") as f:
        data = f.read(MAX_BODY + 1)
    if len(data) > MAX_BODY:
        raise ValueError(f"File exceeds the 1 MiB limit: {Path(path).name}")
    return data.decode("utf-8-sig")


def read_json(path):
    return json.loads(read_text(path))


def folder_evidence(directory, kind):
    directory = Path(directory)
    if kind == "reported":
        report = read_json(directory / "report.json")
        if not isinstance(report, dict):
            raise ValueError("report.json must be a JSON object.")
        return report
    html_path, rdap_path, prices_path = (directory / name for name in ("product.html", "rdap.json", "prices.json"))
    # Do not treat a row without a capture as an observed result. Legitimate
    # capture failures may be represented by raw error JSON or empty saved HTML.
    if not (html_path.is_file() and rdap_path.is_file()):
        raise ValueError("Need product.html and rdap.json for observed evidence.")
    return {"html": read_text(html_path), "rdap": read_json(rdap_path),
            "quotes": read_json(prices_path) if prices_path.is_file() else None}


def fixture_index():
    return {read_json(meta)["url"]: meta.parent for meta in sorted(FIXTURES.glob("*/case.json"))}


def offline(url, as_of, evidence, kind="observed"):
    return assess_report(url, as_of, evidence) if kind == "reported" else assess(url, as_of, **evidence, source=kind)


def live(url, as_of, *, quotes=None, state=None):
    parsed, host, _ = product_shape(url)
    # Query strings can distinguish offers; hashed in the cache key, not saved in clear text.
    cache_key = key_for(ENGINE_VERSION, parsed._replace(fragment="").geturl(), as_of.isoformat(), quotes)
    if state and (saved := state.get(cache_key)):
        return {**saved, "cache": "hit"}
    notes, html, rdap = [], None, None
    try:
        html = fetch_product(url)
    except FetchError as exc:
        notes.append(f"Product page: {exc}")
        # No RDAP after failed product fetch, including blocked DNS answers or redirects.
    else:
        subject = registrable(host, icann_only=True)
        if subject:
            try:
                rdap = json.loads(fetch_rdap(subject))
            except (FetchError, ValueError, RecursionError) as exc:
                notes.append(f"RDAP: {exc}" if isinstance(exc, FetchError) else "RDAP: unreadable registry data.")
    verdict = assess(url, as_of, html=html, rdap=rdap, quotes=quotes, source="live", acquisition=notes)
    if state:
        state.record(verdict, cache_key)
        verdict["cache"] = "miss"
    return verdict


def handler(event, *, state=None):
    """Lambda-shaped local function; no cloud SDK or configuration is used."""
    url = event["url"]
    if event.get("live") is True:
        return live(url, date.today(), quotes=event.get("quotes"), state=state)
    directory = fixture_index().get(url)
    if not directory:
        raise ValueError("No bundled fixture for this URL. Use --demo or explicitly opt in with --live.")
    meta = read_json(directory / "case.json")
    result = offline(url, date.fromisoformat(meta["as_of"]), folder_evidence(directory, "observed"), "fixture")
    if state:
        state.record(result)
    return result
