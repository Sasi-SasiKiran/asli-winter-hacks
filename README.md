# Asli

A festive-season deal checker for links forwarded by friends and family. Paste a product URL to see a risk estimate, four pieces of evidence (including what Asli could not check), and one next step. **Asli does not prove fraud or guarantee a deal is safe.** It does not advise anyone to buy.

Built locally for WeMakeDevs × AWS Winter Hacks, 17–20 December 2026. No credentials, installation, AWS calls, or deployment are needed to run the demo.

## Run it

Requires Python 3.10 or newer, with no third-party Python packages. Run from the repository root:

```sh
python -m asli --demo
python -m asli https://frost-flash.test/products/af-h100
python -m asli --eval fixtures/demo.csv
python -m unittest discover -s tests -v
```

Use `python -m asli` for a paste prompt, or add `--json` for a machine-readable result. The default mode accepts only bundled fixture URLs and never uses the network. All bundled products, storefronts, prices, registration records, and reports are invented. Their domains use `.test`. The demos are a brand store with no strong flags on checks that ran, a trap with three flags, and a sparse listing with insufficient evidence.

Optional: opt in to a public-web check with `python -m asli --live 'YOUR_DIRECT_PRODUCT_URL'`. An HTTPS product request goes to the pasted host. A registry lookup goes through `rdap.org` and may go to the registry it names; it sends only the store's registrable domain. HTTP is allowed, but traffic can be read or altered on the network. Don't paste account, checkout, or session-bearing links. `--prices path/to/prices.json` adds quotes you have sourced separately. Live mode does not shop for comparison prices, and sites that block static requests or require JavaScript may return little or no evidence. The live adapter has offline transport tests, not a live test against real merchants or scams.

`--state-dir .asli-state` optionally saves local evidence summaries (JSON) and caches successfully acquired live results for up to one hour. No cookies, raw HTML, request query strings, or URL paths are saved by the cache. Evidence summaries include the store host and fields shown in the verdict. Delete the state directory to remove them. It is off by default.

## What the signals show

| Signal | Asli checks | What it does not show |
| --- | --- | --- |
| Domain age | Reads an RDAP registration event that matches the domain being checked. Under 90 days is a flag. An ICANN suffix boundary determines which domain to look up. | A new store can be legitimate. An old domain can change hands or host a malicious tenant. The date does not tell us who owns or runs the page. No usable date means unknown. |
| Seller vs. brand | Compares the page's `Offer.seller` (or a visible-in-metadata store name when absent) with the product brand using case and whitespace normalization. Reads ProductGroup variants only when their URL identifies one exact variant. | The listing can misstate either name. A mismatch is shown as context, not a fraud flag: independent retailers are common. A match does not establish brand ownership or authorized reseller status. |
| Price | Compares the offer against a median from at least two distinct merchant domains, in the same currency and condition and with the same brand and manufacturer part number. Flags strictly more than 45% below the median. | Match quality depends on part number accuracy. A seller-provided SKU is not assumed to be a manufacturer part number. The sample does not cover every variant, tax, shipping, coupon, stock status, quote time, or seller reliability. It needs separately supplied quotes; no comparison is better than a guess. |
| Checkout destination | Inspects static anchors and form actions for checkout-related hints and reports their hostnames. An external host on neither the same registrable domain nor the short named-processor list is a flag. | An unrecognized host can be legitimate. A recognized payment processor does not verify the merchant. The page can hide later redirects behind JavaScript or payment steps. Asli does not open any checkout link, submit forms, run scripts, or test a transaction. |

One or more fired flags give **strong flags**. With no flags and evidence for at least two checks, the result is **no strong flags on the checks that ran**. If only zero or one check has evidence and no flags fire, the result is **insufficient evidence**. Every result shows which checks had evidence and says why the others could not run. Asli names missing evidence rather than treating silence as safety. These thresholds are transparent demo heuristics, not calibrated probabilities.

### Live fetch boundaries

Product acquisition sends one HTTP(S) GET to the pasted URL, and follows **no** product redirects, even redirects to a public host. It does not load subresources, run a browser, submit forms, or follow any extracted destination. A pasted URL with recognizable checkout/payment markers is rejected before DNS. A server can still return unexpected content on the first request to an ordinary-looking URL. No arbitrary page detector can promise otherwise. The acquired page is parsed as inert text.

The fetcher accepts public DNS names with default ports and no credentials or proxy, rejects IP literals, rejects every hostname whose answers include a prohibited address, and connects directly to a checked numeric IP. HTTPS still verifies the original requested hostname. Private, loopback, link-local, carrier NAT, multicast, and special/transition ranges are excluded as appropriate to IPv4/IPv6. Responses are limited to a 1 MiB body with a bounded wire budget and eight-second deadline per acquisition. RDAP is separate: up to two HTTPS redirects are eligible only on paths ending in the same RDAP domain lookup; every hop is rechecked. The narrow rules may miss sites that rely on redirects, compressed responses, unsupported response types, or blocked network access. Do not expose the CLI fetcher as a public API without an outbound network policy, quotas, abuse controls, and an independent review.

## Offline evaluation

```sh
python -m asli --eval path/to/cases.csv
python -m asli --eval path/to/cases.csv --json
```

The CSV uses `case_id,url,label,reason,signal,date_checked,evidence_type,confidence,source_url,source_date,group_id,fixture_dir`. Labels are `genuine` or `trap`. Set `date_checked` to the evidence's as-of date (`YYYY-MM-DD`). `fixture_dir` is relative to the CSV directory. Defanged URLs such as `hxxps://fixture[.]test/products/item` are normalized in memory; neither displayed in clickable form nor fetched. Label, expected signal, reason, and other annotations never enter the rules.

- **observed** reads saved `product.html` and `rdap.json`, plus optional `prices.json`. Fixture URLs from the bundled demo can be resolved automatically. For custom individual files, use `product_html`, `rdap_json`, and optional `price_json` CSV columns instead of `fixture_dir`.
- **reported** reads `report.json` with measurements explicitly present in the cited report. A `source_url` must be recorded in the CSV or report. The registered date is a report-derived observation, not an invented RDAP record. Unsupported facts should be omitted. The program does not verify report sources itself. Only the included `.test` example is synthetic; do not suggest synthetic metrics establish real-world accuracy.

`prices.json` is a root array, with records like:

```json
[{"merchant_host":"retailer.test","brand":"Aster Frost","mpn":"AF-H100","condition":"new","price":"2499.00","currency":"INR"}]
```

`price` accepts a JSON number or string. `report.json` has a JSON object root. Supported fields, all optional except the citation if the CSV lacks it, are `source_url`, `registered_on` (ISO date), `brand`, `seller`, `mpn`, `condition`, `price`, `currency`, `checkout_hosts` (array of bare hostnames) and `price_quotes` (array in the same shape as `prices.json`).

Per case, the runner shows evidence type, verdict, fired flags, named gaps and label match. It prints separate outcome counts and coverage for observed and reported cases. For optional binary metrics only, strong flags map to trap and no strong flags maps to genuine. A match against a single-class population is not an estimate of accuracy on a mixed population. Insufficient evidence is an abstention, not a correct guess. Trap recall counts eligible abstained trap cases in its denominator; missing/invalid cases lower coverage and are shown separately. A 100% result on the tiny fictional examples is a fixture check, not an estimate of accuracy on unknown sites. Additional cases need evidence files rather than labels alone. Avoid treating many examples from one source or campaign as independent proof.

### What the 40-case shoe benchmark showed

The separate evaluation pack covers HOKA and On: 20 observed genuine pages across three merchant groups, and 20 historical reported traps across 12 source or campaign groups. Related rows are not independent attacks. The first 13 reported cases come from WIPO decisions, a Chilean government alert, or Forcepoint; the final seven are weaker BBB self-reports or forum reports. All registration ages below are calculated against the CSV check date, not against the original publication or incident date.

| Signal | Observed genuine rows with evidence (of 20) | Reported trap rows with evidence (of 20) |
| --- | ---: | ---: |
| Registration date | 20 | 6 |
| Seller or store vs. brand name | 20 (7 before variant parsing) | 1 |
| Comparable price | 0 | 0 |
| Visible checkout host | 12, all within the store's domain | 0 |

The seller/store name differences were neutral, not flags. The initial outcome model abstained on all 40 rows, both before and after the static ProductGroup parser fix. The current model reports partial evidence without a missing check vetoing the whole verdict:

| Outcome | Observed genuine (20) | Reported trap (20) |
| --- | ---: | ---: |
| Strong flags | 0 | 0 |
| No strong flags on checks that ran | 20 | 0 |
| Insufficient evidence | 0 | 20 |

No flags fired and no case was given a verdict contrary to its label. The 20 historical trap cases still abstained, so trap detection was 0 of 20 on this set. The observed pages all lack a validated price comparison; eight also lack a visible checkout host. The reported cases had at most one check with evidence. This is a change in whether partial evidence is shown, not better trap detection. Signal thresholds did not change, and neither population alone supports a real-world accuracy claim.

Price comparison was implemented but could not be measured on this benchmark. G12 is the only row with two comparison quotes. The parser reads its captured $135 USD sale price for the variant, but the listing exposes a SKU and no explicit manufacturer part number, so Asli does not treat it as a validated price comparison. As a manual check, $135 is about 24.5% below the $178.75 median of the $172.50 and $185 quotes, which would not cross the 45% flag threshold. The other 39 rows have no captured comparison quotes. No new shopping or trap visits were performed to fill the gaps.

## Layout and AWS plan

| Part | Running now | Possible AWS counterpart, not enabled |
| --- | --- | --- |
| Intake and risk checks | `asli/local.py` has a function-shaped handler; `page.py`, `domains.py`, `fetch.py`, and `engine.py` collect and score evidence. | Lambda with restrictive egress and request controls. |
| Reasoning text | `engine.py` formats reasons and the next step from deterministic rules. | Bedrock optionally rephrases small, structured, non-sensitive verdict facts. It should never see raw HTML, modify the verdict or add facts. |
| Verdict cache | `state.py` provides opt-in local SQLite with a one-hour expiry. | DynamoDB with expiry enforced at read time as well as TTL cleanup. |
| Snapshot | `state.py` writes content-addressed JSON evidence summaries to disk. | S3 private evidence storage with a retention policy and scoped access. |
| Tests and reproducibility | `fixtures/`, `tests/` and `asli/evaluate.py`; tests use fake sockets and invented domains. | No AWS requirement for tests. |

This repo has no infrastructure deployment scripts, AWS SDK imports, account configuration, or credentials. These service mappings are a design, not a claim that AWS ran. A deployed or AWS-backed demo is a separate decision. The bundled Public Suffix List data came from the installed `publicsuffix` package, is used only as reference data, and is covered by MPL 2.0 (see `asli/data/MPL-2.0.txt`). It should be updated before a production release.

Development disclosure for the submission write-up: the initial code, fixtures, tests and docs were drafted with an AI coding assistant (Instinct). Keep this disclosure when preparing the entry, and list any other tools used.
