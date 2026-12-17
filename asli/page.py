"""Collect inert page evidence without loading anything referenced by the page."""
from html.parser import HTMLParser
import json
from urllib.parse import urljoin

from .fetch import FetchError, PAYMENT_HOSTS, checkout_hint, public_shape


def objects(value):
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    return []


def name(value):
    if isinstance(value, dict):
        value = value.get("name")
    return value.strip() if isinstance(value, str) and value.strip() else None


def typed(value, kind):
    types = value.get("@type", [])
    if isinstance(types, str):
        types = [types]
    return isinstance(types, list) and any(isinstance(x, str) and x.rstrip("/").rsplit("/", 1)[-1] == kind for x in types)


def referenced_name(value, nodes):
    direct = name(value)
    if direct:
        return direct
    ref = value.get("@id") if isinstance(value, dict) else None
    if not isinstance(ref, str):
        return None
    names = {n for node in nodes if node.get("@id") == ref and (n := name(node.get("name")))}
    return next(iter(names)) if len(names) == 1 else None


def offer_records(product):
    return [o for o in objects(product.get("offers")) if not typed(o, "AggregateOffer")]


def resource(value, url):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed, host, port = public_shape(urljoin(url, value.strip()))
    except (FetchError, ValueError):
        return None
    return (parsed.scheme, host, port, parsed.path or "/", parsed.query)


def select_product(nodes, url):
    """Use exact link identity to select a variant; preserve a lone group's brand."""
    groups = [n for n in nodes if typed(n, "ProductGroup")]
    records = [(n, {}) for n in nodes if typed(n, "Product")]
    for group in groups:
        records.extend((v, group) for v in objects(group.get("hasVariant")) if typed(v, "Product"))
    target = resource(url, url)
    matched = [(product, group) for product, group in records
               if target in [u for item in [product, *offer_records(product)]
                             if (u := resource(item.get("url"), url))]]
    if len(matched) == 1:
        product, group = matched[0]
    elif not groups and len(records) == 1:
        product, group = records[0]
    else:
        return {}, {}, groups[0] if len(groups) == 1 else {}, len(records) > 1
    offers = offer_records(product)
    exact_offers = [o for o in offers if resource(o.get("url"), url) == target]
    if exact_offers:
        offers = exact_offers
    return product, offers[0] if len(offers) == 1 else {}, group, len(offers) > 1


class EvidenceParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.nodes = []
        self.links = []
        self.meta = {}
        self.base = None
        self.anchor = None
        self.form = None
        self.script = None

    def handle_starttag(self, tag, attrs):
        fields = {key: value for key, value in attrs if value}
        if tag == "script" and fields.get("type", "").strip().lower() == "application/ld+json":
            self.script = []
        if tag == "meta":
            key = fields.get("property", fields.get("name", "")).lower()
            if key == "og:site_name" and key not in self.meta and fields.get("content"):
                self.meta[key] = fields["content"].strip()
        if tag == "base" and self.base is None and fields.get("href"):
            self.base = fields["href"]
        if tag == "a" and fields.get("href"):
            self.anchor = (fields["href"], [fields.get("aria-label", "")])
        if tag == "form":
            self.form = (fields.get("action", ""), [fields.get("aria-label", "")])
        if tag in {"button", "input"} and fields.get("formaction"):
            self.links.append((fields["formaction"], fields.get("value", fields.get("aria-label", ""))))

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)
            return
        for item in (self.anchor, self.form):
            if item and len(item[1]) < 30:
                item[1].append(data[:200])

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            try:
                raw = "".join(self.script)
                if len(raw) <= 256_000:
                    self.nodes.extend(objects(json.loads(raw)))
            except (ValueError, RecursionError):
                pass
            self.script = None
        if tag in {"a", "form"}:
            attr = "anchor" if tag == "a" else "form"
            item = getattr(self, attr)
            if item:
                self.links.append((item[0], " ".join(item[1])))
                setattr(self, attr, None)


def extract(html, url):
    parser = EvidenceParser()
    parser.feed(html)
    parser.close()
    nodes = []
    pending = list(parser.nodes)
    while pending and len(nodes) < 1000:
        node = pending.pop()
        nodes.append(node)
        for field in ("@graph", "mainEntity"):
            pending.extend(objects(node.get(field)))
    product, offer, group, ambiguous = select_product(nodes, url)
    publishers = {name(p.get("name")) for p in nodes if any(typed(p, t) for t in ("Organization", "Store", "OnlineStore"))} - {None}
    store = parser.meta.get("og:site_name") or (next(iter(publishers)) if len(publishers) == 1 else None)
    seller = referenced_name(offer.get("seller"), nodes)
    brand = referenced_name(product.get("brand") or group.get("brand"), nodes)
    checkout = set()
    base = url
    if parser.base:
        try:
            base = urljoin(url, parser.base.strip())
            public_shape(base)
        except (FetchError, ValueError):
            base = None
    for link, text in parser.links:
        # Inspect URL attributes as text only. No fetch, submit, DNS or JS.
        try:
            target, host, _ = public_shape(urljoin(base or "", link.strip()) if link else url)
        except (FetchError, ValueError):
            continue
        if host in PAYMENT_HOSTS or checkout_hint(target.path) or checkout_hint(target.query) or checkout_hint(text):
            checkout.add(host)
    return {"brand": brand, "mpn": name(product.get("mpn")), "sku": name(product.get("sku")),
            "seller": seller or store, "seller_field": "Offer.seller" if seller else "page store name",
            "condition": offer.get("itemCondition"), "price": offer.get("price"),
            "currency": offer.get("priceCurrency"), "checkout_hosts": sorted(checkout),
            "multiple_products": ambiguous}
