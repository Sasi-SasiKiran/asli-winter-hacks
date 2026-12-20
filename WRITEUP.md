# Asli

**A second look at the deal links your family forwards.**

WeMakeDevs × AWS Winter Hacks, 17–20 December 2026.

---

## The problem

Every festive season the same link arrives, forwarded by a cousin, a neighbour, a
college group. *Eighty percent off, today only.* The price is a third of what the
thing costs anywhere else, and it is 11pm, and the sale ends at midnight.

You have two bad options: pay and hope, or refuse and look like the person who
does not believe their cousin. Asli is for that moment. Paste the link and get a
risk estimate, the evidence behind it, the evidence it does not have, and one
next step.

Asli never says a listing is safe, and never says to buy. It says what it could
check, what it found, and what is still unknown.

## What it does

One input, one screen:

1. **The verdict.** Strong flags, no strong flags on the checks that ran, or
   insufficient evidence.
2. **What it rests on.** Each check that produced evidence, with the evidence in
   plain words.
3. **What is missing.** Each check that could not run, and why.
4. **What Asli will not conclude.** The specific claims this verdict does not
   support.
5. **One next step.** Pause and verify, or verify and carry on, or find a listing
   with more to go on.

```
python -m asli --serve        # judge screen at http://127.0.0.1:8000
python -m asli --demo         # the same verdicts in the terminal
python -m unittest discover -s tests
```

## The four signals

| Signal | What Asli reads | What it proves | What it cannot prove |
| --- | --- | --- | --- |
| Domain age | An RDAP registration event whose name matches the domain being checked | When that domain was registered | Who owns it, who runs it, or whether an old domain has changed hands |
| Seller vs. brand | The page's `Offer.seller` compared with the product brand | Whether the two names match | That either name is true, or that the seller is authorized |
| Price | The offer against a median of two or more independent merchant quotes for the same brand, part number, condition and currency | Whether the listing is far below the market it is being compared to | That the comparison quotes are honest, or that the part number is the manufacturer's |
| Checkout destination | Static anchors and form actions near checkout | Where the visible checkout points | Where the payment step really goes. Asli opens nothing |

A mismatch on seller and brand is shown as context, not a flag: independent
retailers are ordinary and legitimate. A new domain, a price far below a real
median, or a visible checkout that leaves the store's domain are the three that
raise a flag.

Two thresholds are deliberately simple and stated on screen: 90 days for a new
domain, 45% below the median price. They are transparent demo heuristics, not
calibrated probabilities, and they were not tuned on the benchmark below.

## What we measured, and what we did not

This is the part we would want a judge to check hardest, because it is the part
that is easiest to overstate.

**Measured: false alarms on real pages.** We ran 20 genuine HOKA and On
storefront pages, saved as real page captures with real registry records, from
three merchant groups. Asli returned a usable answer on all 20: *no strong flags
on the checks that ran*, zero false alarms in this sample. Every row named the
checks it could not run.

| Check | Genuine saved pages with usable evidence | Historical report rows with usable evidence (audit only) |
| --- | ---: | ---: |
| Registration date | 20/20 | 6/20 |
| Seller or store vs. brand | 20/20 | 1/20 |
| Comparable price | 0/20 | 0/20 |
| Visible checkout host | 12/20, all inside the store's domain | 0/20 |

All 20 genuine pages were missing a comparable price, because none had quotes the
engine could use. One page (G12) had two captured quotes: its $135 price sits
about 24.5% below the $178.75 median, which is inside the 45% cutoff, and the
page identifies its variant by SKU rather than an explicit manufacturer part
number, so Asli did not count it as a validated price check at all. Eight pages
also had no visible checkout destination.

**Not measured: detection on real scams.** The 20 historical rows are reports of
suspected traps. We used them as an evidence-availability audit, not a detection
test: they do not carry the page, comparison and checkout evidence needed to
replay the checks, and scoring them would have meant inventing that evidence.
Detection is *demonstrated* on three invented `.test` fixtures: one ordinary
storefront, one that trips three flags, and one with almost nothing on it.

**Not measured: live behaviour.** The live fetch path has offline transport tests
against fake sockets. It has never been run against a real merchant or a real
trap. Anyone pasting a real link into `--live` is the first to do so.

What that means: this measures how often the checks alarm on real, saved,
legitimate pages. It does not measure how often they catch a real scam. Those are
two different numbers, and blending them into one "accuracy" figure would be the
dishonest thing to do here.

**What would close the gap.** Current captures of confirmed malicious storefronts
from a public blocklist, run through the same checks. Collecting them means a
machine visiting known-bad sites: exposure to tracking and hostile content, the
question of how those captures were obtained, and the real risk of labelling a
legitimate new store as a scam. That work is a separate decision with its own
consent and safety review, and it was deliberately not done for this entry.

## What Asli refuses to conclude

- That a listing is fraud, or that a store is honest. It reports evidence.
- That a listing is safe. Missing evidence is not safety, and none of the four
  checks verifies the seller.
- That a product is genuine or a price is a real deal. The price check compares
  quotes that were supplied to it.
- Anything behind the checkout. Asli never opens a checkout or payment link,
  submits a form, or runs a page's scripts.

## Limits worth naming

- No JavaScript. Sites that render their offer client-side, or block static
  requests, produce little evidence. That outcome is reported as *insufficient
  evidence*, never as a clean result.
- RDAP is ICANN-shaped. Registries that answer differently come back as unknown.
- Price comparison needs quotes you supply. Asli does not shop for you, and a
  missing comparison is better than a guessed one.
- Name matching is not identity. Two matching names can still be two different
  companies.
- The whole thing is an evidence report, not a security guarantee.

## Safety of the tool itself

Because the input is a URL from a stranger, the fetcher is written like a
boundary: public DNS names only, every resolved address checked and rejected if
private, loopback, link-local, carrier-NAT or special, then a direct connection to
the checked address; no product redirects; a 1 MiB body cap and an eight-second
deadline; checkout-looking URLs rejected before DNS; no credentials, no forms, no
scripts, no subresources. The acquired page is parsed as inert text. The narrow
rules will miss sites that need redirects or compression, which is reported as
missing evidence.

## On AWS: the SAM application, and the design beyond it

| Part | Running now | Counterpart on AWS, not enabled |
| --- | --- | --- |
| Intake and checks | A function-shaped handler in `asli/local.py` | Lambda with restrictive egress |
| Reasoning text | Deterministic templates over structured facts | Bedrock to rephrase those facts only: no raw HTML, no new facts, no verdict changes |
| Verdict cache | Opt-in SQLite with a one-hour expiry | DynamoDB with expiry checked at read time |
| Evidence snapshots | Content-addressed JSON on disk | S3 private bucket with retention and scoped access |

The AWS SAM application in `template.yaml` is what runs: one function, `asli.lambda_handler.handler`, invoking the same `asli.local.handler` the CLI and the screen use, and AWS's SAM CLI runs it locally with no account and no credentials. No AWS SDK import, credential, configuration or deployment script exists in this repository, and no AWS service was called; the service mapping below is a design for a deployment that has not been made. Turning it on
is a separate decision, and a demo backed by paid services is not something we
would switch on to win a weekend.

## Disclosure

The initial code, fixtures, tests and documentation were drafted with an AI
coding assistant (Instinct). Every number in this write-up comes from a command
in the repository that anyone can re-run.
