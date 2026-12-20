# Asli

A festive-season deal checker for links forwarded by friends and family. Paste a product URL to see a risk estimate, four pieces of evidence (including what Asli could not check), and one next step. **Asli does not prove fraud or guarantee a deal is safe.** It does not advise anyone to buy.

Built for WeMakeDevs × AWS Winter Hacks, 17–20 December 2026. The demo needs no credentials, no installation and no deployment. The project runs on AWS open-source tooling: its one function is an AWS SAM application, invocable locally with the SAM CLI and no AWS account, and no AWS service is called and nothing is deployed.

## Run it

Requires Python 3.10 or newer, with no third-party Python packages. Run from the repository root:

```sh
python -m asli --serve                      # judge screen at http://127.0.0.1:8000
python -m asli --demo                       # the same verdicts in the terminal
python -m asli https://frost-flash.test/products/af-h100
python -m asli --eval fixtures/demo.csv
python -m unittest discover -s tests -v
```

## Run the same function on AWS tooling, with no account

`template.yaml` is an AWS SAM application with one function, `asli.lambda_handler.handler`, which calls the same `asli.local.handler` that the CLI and the judge screen call. With the AWS SAM CLI installed, the function runs on your own machine:

```sh
sam local invoke AsliCheck --event events/fixture.json
```

### Without a container runtime

SAM's local invoke needs Docker. If there is none, AWS's Lambda Runtime Interface Emulator runs the same handler over the Lambda runtime API instead, and also needs no AWS account:

```sh
pip install awslambdaric
AWS_LAMBDA_FUNCTION_HANDLER=asli.lambda_handler.handler \
  aws-lambda-rie python3 -m awslambdaric asli.lambda_handler.handler &
curl -X POST http://127.0.0.1:8080/2015-03-31/functions/function/invocations \
  -d '{"url":"https://frost-flash.test/products/af-h100"}'
```

The emulator answers with the same verdict the CLI and the screen print. It is AWS's own runtime emulator, the component SAM uses inside its container, running here as a process.

That is AWS SAM CLI, an AWS open-source tool, executing this project's real code path. It needs no AWS account, no credentials and no bill, and it is not a deployment: nothing is created in any AWS account, and the function makes no network call unless the event asks for a live fetch.

Use `python -m asli` for a paste prompt, or add `--json` for a machine-readable result. The default mode accepts only bundled fixture URLs and never uses the network. All bundled products, storefronts, prices, registration records, and reports are invented. Their domains use `.test`. The demos are a brand store with no strong flags on checks that ran, a trap with three flags, and a sparse listing with insufficient evidence.

Optional: opt in to a public-web check with `python -m asli --live 'YOUR_DIRECT_PRODUCT_URL'`. An HTTPS product request goes to the pasted host. A registry lookup goes through `rdap.org` and may go to the registry it names; it sends only the store's registrable domain. HTTP is allowed, but traffic can be read or altered on the network. Don't paste account, checkout, or session-bearing links. `--prices path/to/prices.json` adds quotes you have sourced separately. Live mode does not shop for comparison prices, and sites that block static requests or require JavaScript may return little or no evidence. The live adapter has offline transport tests, not a live test against real merchants or scams.

`--state-dir .asli-state` optionally saves local evidence summaries (JSON) and caches successfully acquired live results for up to one hour. No cookies, raw HTML, request query strings, or URL paths are saved by the cache. Evidence summaries include the store host and fields shown in the verdict. Delete the state directory to remove them. It is off by default.

## The judge screen

`python -m asli --serve` opens one page on loopback: paste a link, get the verdict
in a few milliseconds. It is a shell over the same `handler()` the CLI uses, so
there is one engine and no demo-only code path. It uses the standard library
only, with no CDN, web font, or external asset, so it works with no network.

The page shows the verdict first, then **what it rests on**, **what is missing**,
**what Asli will not conclude**, and one next step. Three chips run the bundled
fictional pages: one ordinary storefront, one that trips three flags, one with
almost nothing on it.

A link the offline build has no saved evidence for is **refused on screen**, with
the reason and the one command that would change it. The page does not guess a
verdict to fill the space. Real links are only fetched when the server is started
with `--live`, which is a startup decision rather than a per-request toggle. A
pasted checkout or payment URL is refused before any network call, offline or not.

`WRITEUP.md` is the judge-facing write-up, including what was measured and what
was not. `VIDEO.md` is the recording script and shot list.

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

Per case, the runner shows evidence type, verdict, fired flags and named gaps. For observed fixtures it also gives a label match when a verdict is possible. It counts strong flags on genuine observed cases as false alarms and shows the denominator. Reported rows are an evidence-availability audit only and do not receive label matches or a detection score.

### Measured: false alarms on genuine storefront pages

We checked 20 genuine HOKA and On storefront pages across three merchant groups, using real saved product pages and real registry records. Asli returned a usable result on all 20: **no strong flags on the checks that ran, with zero false alarms in this sample**. Every row named the checks it could not run. This measures false alarms on these pages, not the chance that an unknown store is safe.

| Signal | Observed genuine rows with usable evidence | Historical report rows with usable evidence (audit only) |
| --- | ---: | ---: |
| Registration date | 20/20 | 6/20 |
| Seller or store vs. brand name | 20/20 (7/20 before variant parsing) | 1/20 |
| Comparable price | 0/20 | 0/20 |
| Visible checkout host | 12/20, all within the store's domain | 0/20 |

Price was a named gap on all 20 genuine pages because no row had quotes the engine could use. G12 was the only row with two captured comparison quotes. Its $135 USD sale was about 24.5% below the $178.75 quote median, below the 45% cutoff as a manual check. The page identified the variant by SKU, not by explicit manufacturer part number, so Asli did not count it as a validated price check. The other 19 genuine pages had no captured quotes. Eight pages also lacked a visible checkout destination. The initial outcome model abstained on all 20; the current model shows partial findings without changing any signal cutoff.

### Demonstrated, not measured: detection

The fictional trap fixture exercises three flags end to end: recent registration, unusually low comparable price, and an unrecognized external checkout host. Detection **was not measured on real traps**. The historical reports did not have the product, comparison and checkout evidence needed to recreate those checks offline. Capturing such evidence live would mean our machine visiting known-bad sites, which we deliberately did not do. The reports are an evidence-availability audit, not a fraud detection test.

To close the gap, a separate evaluation would need current captures of confirmed malicious storefronts from a public blocklist and the same checks on those captures; collecting them would mean contacting known-bad sites and risk exposing the collector to tracking, hostile content, or malware.

## Layout and AWS plan

| Part | Running now | Possible AWS counterpart, not enabled |
| --- | --- | --- |
| Intake and risk checks | `asli/local.py` has a function-shaped handler; `page.py`, `domains.py`, `fetch.py`, and `engine.py` collect and score evidence. | Lambda with restrictive egress and request controls. |
| Judge screen | `asli/web.py` serves one loopback page over that same handler, standard library only. | The same handler behind a hosted API; not built and not enabled. |
| Reasoning text | `engine.py` formats reasons and the next step from deterministic rules. | Bedrock optionally rephrases small, structured, non-sensitive verdict facts. It should never see raw HTML, modify the verdict or add facts. |
| Verdict cache | `state.py` provides opt-in local SQLite with a one-hour expiry. | DynamoDB with expiry enforced at read time as well as TTL cleanup. |
| Snapshot | `state.py` writes content-addressed JSON evidence summaries to disk. | S3 private evidence storage with a retention policy and scoped access. |
| Tests and reproducibility | `fixtures/`, `tests/` and `asli/evaluate.py`; tests use fake sockets and invented domains. | No AWS requirement for tests. |

What runs today is the AWS SAM application in `template.yaml`: one function, invoked locally with the SAM CLI, over this same engine. The service mappings below are a design for a deployment that has not been made. There are no deployment scripts, no AWS SDK imports, no account configuration and no credentials, and no AWS service was called. The bundled Public Suffix List data came from the installed `publicsuffix` package, is used only as reference data, and is covered by MPL 2.0 (see `asli/data/MPL-2.0.txt`). It should be updated before a production release.

Development disclosure: the initial code, fixtures, tests and docs were drafted with an AI coding assistant (Instinct). `WRITEUP.md` carries the same disclosure for the submission, and every measurement in it comes from a command in this repository. Add any other tools used before submitting.
