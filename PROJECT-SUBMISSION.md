# ForecastCourt — Project submission fields

- Contribution Type: Builder → Projects
- Date: 12/14/2026
- Project name: ForecastCourt
- Logo: docs/logo.png (512x512 PNG)
- Primary tag: Prediction Markets
- Tag 1 / Tag 2: choose closest in form (e.g. Resolution / Oracle / Evidence)

## One-liner
Prediction-market resolution by validator consensus, so markets settle on evidence, not say-so.

## Description
ForecastCourt is for prediction-market operators and traders who stall when one resolver grades ambiguous real-world events. A market registers a question with 2-6 weighted resolution criteria and yes/review thresholds. Anyone submits a claim with public evidence URLs. GenLayer validators independently fetch the evidence, score every criterion, and must agree on satisfaction bands plus gate outcome; deterministic code derives RESOLVED_YES, NEEDS_REVIEW, RESOLVED_NO, or INCOMPLETE with the score withheld when evidence is insufficient. One appeal with new evidence is allowed. The live frontend reads StudioNet state and sends wallet-signed register, submit, and resolve transactions. No custody; market rules remain authoritative.

## How-to
1. Open https://jkislew.github.io/forecastcourt/ and confirm the live seed market loads from StudioNet.
2. Connect a browser wallet; the app switches it to StudioNet.
3. Register a market with the prefilled criteria, or use seed market ID 1.
4. Submit a claim with public evidence URLs, then Resolve by consensus and Read verdict.

## Expected verification outcome
Seed market #1 (Will the demo event happen before the deadline?) is visible on load; registering creates a new market ID, submitting creates a claim, and resolution stores RESOLVED_YES, NEEDS_REVIEW, RESOLVED_NO, or INCOMPLETE readable via get_verdict.

## Links
- Website: https://jkislew.github.io/forecastcourt/
- GitHub / Evidence: https://github.com/jkislew/forecastcourt
- Contract: https://explorer-studio.genlayer.com/address/0x1eC3Bfa14E75bCbCaA64FdfA96945436642eAa58
- Demo video: optional, leave empty
