# ForecastCourt

Prediction-market resolution by GenLayer validator consensus.

Prediction markets stall when one resolver grades ambiguous real-world
events behind closed doors. ForecastCourt registers a market question
with 2-6 weighted resolution criteria (basis points summing to 10000)
and yes/review thresholds. Anyone submits a resolution claim with
public evidence URLs; GenLayer validators independently fetch the
evidence and score every criterion 0-100, or null when the evidence
does not settle it.

Consensus pins satisfaction bands (weak/developing/solid/strong) per
criterion plus the identical gate outcome, so honest assessors within
a band agree. A deterministic gate derives `confidence_score` and
`RESOLVED_YES`, `NEEDS_REVIEW`, `RESOLVED_NO`, or `INCOMPLETE` — with
the score withheld while any criterion is unverified, so a partial
read can never masquerade as a resolution. The claimant may appeal
once with new evidence; that second result is final.

Market contracts read `get_verdict(claim_id)` and branch on outcome.
ForecastCourt custodies no funds and does not replace a market's own
rules or dispute process.

## Live

- App: https://jkislew.github.io/forecastcourt/
- Contract (StudioNet): `0x1eC3Bfa14E75bCbCaA64FdfA96945436642eAa58`
- Explorer: https://explorer-studio.genlayer.com/address/0x1eC3Bfa14E75bCbCaA64FdfA96945436642eAa58

## How to use

1. Open the app and confirm the live seed market loads from StudioNet.
2. Connect a browser wallet; the app switches it to StudioNet.
3. Register a market with the prefilled criteria, or use seed market ID 1.
4. Submit a claim with public evidence URLs, then Resolve by consensus
   and Read verdict.

## Develop

```bash
python -m pytest tests/ -v        # 10 Direct Mode tests
python scripts/deploy.py          # deploy + seed market on StudioNet
```

## Layout

- `contracts/forecast_court.py` — Intelligent Contract
- `tests/test_forecast_court.py` — Direct Mode tests
- `docs/index.html` — static frontend (genlayer-js, wallet-signed writes)
- `docs/logo.png` — project logo
- `scripts/deploy.py` — StudioNet deploy + seed
