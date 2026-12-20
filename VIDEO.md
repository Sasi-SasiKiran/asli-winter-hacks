# Video script and shot list

Target 2:45 to 3:00. Screen recording with voice-over, no face needed. Everything
below runs offline, so nothing in the video depends on the network or on a live
site.

Two rules for the recording:

- **Do not demo `--live` against a real store in the video.** The live path has
  never touched a real merchant, and the video should not be the first time.
- **Do not say "detects scams", "AI fraud detection", or "safe".** The strongest
  thing in this project is that it does not claim those.

---

## Before you hit record

| Step | Why |
| --- | --- |
| `cd asli` in a fresh terminal, font 18pt or larger | Readable at 1080p |
| Browser window 1280×800, zoom 125%, bookmarks bar hidden | The screen is designed for one column |
| Close every other tab, notification, and chat window | A popup mid-take means a retake |
| Start the server before recording: `python -m asli --serve` | So the URL bar shows a clean localhost page |
| Have the three demo links ready as the page chips | One click each, no typing mistakes on camera |
| Do a silent 15-second test take and watch it back | Catches a wrong window or a muted mic |

Record at 1080p30. One take is fine; the demo is deterministic and instant.

---

## Shot list

| Time | On screen | Action |
| --- | --- | --- |
| 0:00 | Title card, dark, "Asli" | — |
| 0:05 | The screen, empty box | Paste the trap link, press Check |
| 0:12 | Strong flags card | Scroll slowly to "What this rests on" |
| 0:30 | The three evidence rows | Hover nothing, just read |
| 1:05 | "What Asli will not conclude" | Scroll to it and pause |
| 1:25 | Click the `winter-board.test` chip | Insufficient evidence card |
| 1:45 | Click the `asterfrost.test` chip | No strong flags card |
| 2:05 | Paste a real link (`https://example.com/products/thing`) | The offline refusal |
| 2:30 | Terminal: `python -m unittest discover -s tests` | Tests pass |
| 2:45 | Title card with the repo link | — |

---

## Narration

**0:00 — 0:15**

> Every festive season, a link arrives from someone you know. Eighty percent off,
> today only. The price is a third of what it costs anywhere else. And you have to
> decide in about ten seconds.

**0:15 — 0:35**

> This is Asli. You paste the link. It gives you a risk estimate, the evidence
> behind it, and the evidence it doesn't have.

*(Paste `https://frost-flash.test/products/af-h100`. Press Check. The card appears
in under a tenth of a second.)*

**0:35 — 1:05**

> Three checks fired. The domain was registered sixteen days ago. The listed price
> is more than forty-five percent below the median of three independent quotes for
> the same part. And the visible checkout points outside the store, to a host Asli
> doesn't recognise.

*(Scroll to the evidence rows.)*

**1:05 — 1:25**

> Every flag says what it does not prove. The seller's name differs from the
> brand, and that is shown as context, not a flag, because independent retailers
> are normal. And the verdict is not "this is a scam". It's "pause, and check the
> store before you share payment details."

**1:25 — 1:45**

> Here's a listing with almost nothing on it. Nothing fired, but nothing could be
> checked either. So it says insufficient evidence, and names each check that came
> back empty. Silence is not a clean bill of health.

**1:45 — 2:05**

> And here's an ordinary storefront. All four checks ran and nothing fired. The
> screen still says missing evidence is not safety, and that none of these four
> checks verifies the seller.

**2:05 — 2:30**

> One more thing, because it's the part I care about. Paste a link it has no saved
> evidence for, and it refuses. It doesn't guess a verdict, and it doesn't hide
> behind a colour. It says: this build runs offline, here is the one command that
> changes that, and nothing was concluded about this link.

**2:30 — 2:45**

> It's also an AWS SAM application. One function, and AWS's own SAM CLI runs it
> on my machine: no account, no credentials, nothing deployed, and no AWS service
> called. Same code the screen just ran, invoked as a Lambda.

*(Cut to the terminal. With Docker and the SAM CLI installed, this is the beat that
counts: `sam build` then `sam local invoke AsliCheck --event events/fixture.json`,
the function running under the SAM runtime. If there is no container runtime on the
machine, call the same Lambda entry point directly instead, and say plainly that
this is the function running on its own rather than under SAM:
`python -c "from asli.lambda_handler import handler; print(handler({'url':'https://frost-flash.test/products/af-h100'})['verdict'])"`.
Then show the tests passing.)*

**2:45 — 3:00**

> What it measures: twenty real, saved storefront pages, twenty usable answers,
> zero false alarms in that sample. What it doesn't: detection on real scams. That
> is demonstrated on three invented fixtures, and the README says so in those
> words. Repo's below.

---

## If the limit is 2 minutes

Cut the 1:45–2:05 section (the ordinary storefront) and shorten 2:30–2:45 to one
sentence: *"It runs entirely locally, with no cloud spend and no model writing the
verdict."* That lands at about 1:55.

## Do not say

| Instead of | Say |
| --- | --- |
| "detects scam sites" | "flags three things that are worth pausing on" |
| "keeps you safe" | "shows you what it could and couldn't check" |
| "AI-powered" | "deterministic rules you can read" |
| "100% accurate" or "no false positives" | "zero false alarms in this sample of twenty pages" |
| "we tested it on real scams" | "detection is demonstrated on invented fixtures" |
