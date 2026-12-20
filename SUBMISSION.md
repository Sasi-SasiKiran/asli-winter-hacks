# Submission sheet

Everything the Winter Hacks form asks for, ready to paste. Fill the two blanks and submit.

**Project name**

Asli

**One line**

A forwarded shopping link, checked before you pay: what the evidence supports, what it cannot check, and one next step.

**Repository**

https://github.com/Sasi-SasiKiran/asli-winter-hacks

**Demo video**

_(paste the YouTube link here, set to public or unlisted, and open it in a signed-out browser to confirm it plays)_

**Where AWS fits**

Asli is an AWS SAM application. `template.yaml` declares one function, `asli.lambda_handler.handler`, which runs the same engine the judge screen runs, and AWS's own SAM CLI invokes it locally with no account, no credentials and no bill:

```sh
sam build
sam local invoke AsliCheck --event events/fixture.json
```

Nothing is deployed and no AWS service is called. The write-up maps each part to the AWS service it would use in a deployment, and says plainly that the mapping is a design rather than a claim.

**What it does**

Paste a product URL. Asli returns a risk estimate, four pieces of evidence including what it could not check, and one next step. It does not prove fraud and does not advise anyone to buy. When the evidence is thin it refuses instead of guessing.

**AI tools used**

Instinct, an AI coding assistant, for the initial code, fixtures, tests and documentation. Every number in the write-up comes from a command in this repository.

**Measured, honestly**

Twenty real saved storefront pages: twenty usable qualified answers, zero false alarms in that sample. Detection of real scams is demonstrated on three invented fixtures only, and the write-up says so in those words.

**Before you press submit**

- The video link opens in a signed-out browser.
- The repository is public.
- One entry per team, before the deadline on the hackathon page.
