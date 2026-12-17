"""Pure, repeatable, explainable rules. Unknown is never a clean bill of health."""
from datetime import date, datetime, timezone
from decimal import Decimal, DecimalException
import re
from statistics import median
import unicodedata

from .domains import registrable
from .fetch import PAYMENT_HOSTS, FetchError, product_shape, public_shape
from .page import extract

RECENT_DAYS = 90
PRICE_CUTOFF = Decimal("0.55")
ENGINE_VERSION = "0.2.0"


def say(value, limit=100):
    return (" ".join("".join(c for c in str(value) if not unicodedata.category(c).startswith("C")).split()))[:limit]


def signal(key, state, evidence):
    return {"id": key, "state": state, "evidence": evidence}


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split()) if isinstance(value, str) else ""


def amount(value):
    try:
        number = Decimal(str(value))
        if number.is_finite() and Decimal("0.01") <= number <= Decimal("1000000000"):
            return number.quantize(Decimal("0.01"))
    except DecimalException:
        pass
    return None


def parse_day(value):
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return moment.astimezone(timezone.utc).date() if moment.tzinfo else None
    except (ValueError, OverflowError):
        return None


def domain_signal(host, as_of, rdap):
    subject = registrable(host, icann_only=True)
    missing = f"No usable RDAP registration date for {subject or host}."
    if not isinstance(rdap, dict) or not subject:
        return signal("domain_age", "unknown", missing)
    ldh = rdap.get("ldhName")
    if not isinstance(ldh, str) or ldh.casefold().rstrip(".") != subject:
        return signal("domain_age", "unknown", missing)
    events = rdap.get("events")
    dates = {day for event in events if isinstance(event, dict) and event.get("eventAction") == "registration"
            and (day := parse_day(event.get("eventDate")))} if isinstance(events, list) else set()
    if len(dates) != 1:
        return signal("domain_age", "unknown", missing)
    registered, = dates
    return registration_signal(subject, registered, as_of, "RDAP lists")


def registration_signal(subject, registered, as_of, prefix):
    if not registered:
        return signal("domain_age", "unknown", f"{prefix}: no registration date for {subject}.")
    days = (as_of - registered).days
    if days < 0:
        return signal("domain_age", "unknown", "Registration date is later than the check date.")
    return signal("domain_age", "flag" if days < RECENT_DAYS else "observed",
                  f"{prefix} {subject} as registered on {registered} ({days:,} days before this check).")


def seller_signal(page, prefix="The page"):
    brand, seller = page.get("brand"), page.get("seller")
    if not brand or not seller:
        return signal("seller_brand", "unknown", "The page did not name both a single product brand and a seller or store.")
    lead = f"{prefix} names {say(brand)} as the brand and {say(seller)} as the {page['seller_field']}."
    if normalized(brand) != normalized(seller):
        return signal("seller_brand", "context", lead + " The names differ; an independent retailer can be legitimate.")
    return signal("seller_brand", "observed", lead + " The names match; the claim is not independently verified.")


def condition(value):
    key = normalized(value).rstrip("/").rsplit("/", 1)[-1]
    return {"newcondition": "new", "usedcondition": "used", "refurbishedcondition": "refurbished", "damagedcondition": "damaged"}.get(key, key)


def price_signal(host, page, quotes):
    key = "price_gap"
    brand, mpn = normalized(page.get("brand")), normalized(page.get("mpn"))
    cond, cur = condition(page.get("condition")), normalized(page.get("currency")).upper()
    listing = amount(page.get("price"))
    if page.get("multiple_products"):
        return signal(key, "unknown", "No single product offer could be selected.")
    gaps = [name for name, available in (
        ("price", listing), ("currency", re.fullmatch(r"[A-Z]{3}", cur)), ("brand", brand),
        ("manufacturer part number", mpn), ("condition", cond in {"new", "used", "refurbished", "damaged"}),
    ) if not available]
    if gaps:
        return signal(key, "unknown", "Missing or unreadable for a comparable offer: " + ", ".join(gaps) + ".")
    merchants = {}
    for quote in quotes if isinstance(quotes, list) else []:
        if not isinstance(quote, dict):
            continue
        if (normalized(quote.get("brand")), normalized(quote.get("mpn")), condition(quote.get("condition")),
                normalized(quote.get("currency")).upper()) != (brand, mpn, cond, cur):
            continue
        try:
            raw_host = quote.get("merchant_host")
            qp, qhost, _ = public_shape(f"https://{raw_host}")
            group = registrable(qhost)
        except FetchError:
            continue
        price = amount(quote.get("price"))
        if price and not (qp.path or qp.query or qp.fragment) and group and group != registrable(host):
            # Prefer the lower independent quote per merchant, conservatively.
            merchants[group] = min(price, merchants.get(group, price))
    if len(merchants) < 2:
        return signal(key, "unknown", f"Need two independent matching {cur} merchant quotes; found {len(merchants)}.")
    baseline = median(merchants.values())
    detail = (f"Listed at {cur} {listing:,.2f}; median of {len(merchants)} same-brand, part-number and condition quotes "
              f"is {cur} {baseline:,.2f} ({', '.join(sorted(merchants)[:5])}{', …' if len(merchants) > 5 else ''}).")
    flag = listing < baseline * PRICE_CUTOFF
    return signal(key, "flag" if flag else "observed", detail + (" Listed price is more than 45% below the median." if flag else " No gap over 45% found."))


def checkout_signal(host, page, reported=False):
    key = "checkout_host"
    hosts = page.get("checkout_hosts", [])
    if not hosts:
        return signal(key, "unknown", "No checkout destination was reported." if reported else "No checkout destination was visible in static HTML. No checkout was opened.")
    own = registrable(host)
    external = [h for h in hosts if (h != host and (not own or registrable(h) != own))]
    others = [h for h in external if h not in PAYMENT_HOSTS]
    if others:
        return signal(key, "flag", ("Reported checkout points outside the store to " if reported else "Visible checkout points outside the store to ") + ", ".join(others[:5]) +
                      ". Asli did not recognize the host or verify its relationship to the store. No link was opened.")
    if external:
        return signal(key, "observed", ("The report names a known processor hostname (" if reported else "The page advertises checkout on a known processor hostname (") +
                      ", ".join(external[:5]) + "). This is not merchant verification; no link was opened.")
    return signal(key, "observed", ("Reported checkout stays on the store's domain. " if reported else "Visible checkout stays on the store's domain. ") + "No link was opened; the later flow is unknown.")


def assess(url, as_of, *, html=None, rdap=None, quotes=None, source="fixture", acquisition=None):
    _, host, _ = product_shape(url)
    page = extract(html, url) if html is not None else {}
    signals = [domain_signal(host, as_of, rdap), seller_signal(page), price_signal(host, page, quotes), checkout_signal(host, page)]
    return summarize(host, as_of, source, signals, acquisition)


def assess_report(url, as_of, report):
    _, host, _ = product_shape(url)
    subject = registrable(host, icann_only=True) or host
    page = {k: report[k] for k in ("brand", "mpn", "seller", "condition", "price", "currency") if k in report}
    for k in ("brand", "mpn", "seller"):
        if not isinstance(page.get(k), str):
            page.pop(k, None)
    page["seller_field"] = "seller"
    hosts = set()
    targets = report.get("checkout_hosts")
    for target in targets if isinstance(targets, list) else []:
        try:
            parts, candidate, _ = public_shape(f"https://{target}")
            if not (parts.path or parts.query or parts.fragment):
                hosts.add(candidate)
        except FetchError:
            continue
    page["checkout_hosts"] = sorted(hosts)
    signals = [registration_signal(subject, parse_day(report.get("registered_on")), as_of, "The report lists"),
               seller_signal(page, "The report"), price_signal(host, page, report.get("price_quotes")),
               checkout_signal(host, page, reported=True)]
    return summarize(host, as_of, "reported", signals, ["Report-derived observations only. No site was fetched."])


def summarize(host, as_of, source, signals, acquisition):
    flagged = [s["id"] for s in signals if s["state"] == "flag"]
    gaps = [s["id"] for s in signals if s["state"] == "unknown"]
    checked = [s["id"] for s in signals if s["state"] != "unknown"]
    if flagged:
        verdict, action = "strong_flags", "Pause and verify the store and offer independently before sharing payment details."
    elif len(checked) < 2:
        verdict, action = "insufficient_evidence", "Too few checks had evidence; verify the store and offer independently."
    else:
        verdict, action = "no_strong_flags", "Verify the seller and checkout independently; missing evidence is not safety."
    return {"engine_version": ENGINE_VERSION, "as_of": as_of.isoformat(), "source": source, "host": host,
            "verdict": verdict, "flagged": flagged, "checked": checked, "gaps": gaps, "signals": signals,
            "next_step": action, "disclaimer": "Evidence-based risk estimate, not proof of fraud or a guarantee of safety.",
            "acquisition_notes": list(acquisition or [])}
