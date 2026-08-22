# moneyleak — spec

**Find the money quietly leaving your account. Entirely on your machine.**

Point it at a bank or card CSV export. It finds forgotten subscriptions, catches
price increases on recurring charges, spots duplicate services, and projects what
the leak costs you per year. Nothing is uploaded. No bank login. No account.

## Why this doesn't exist yet

Every competitor is a SaaS that wants your banking credentials via Plaid. That's a
trust barrier most people won't cross for a tool that just reads a CSV. The whole
category is closed to anyone unwilling to hand over bank access — which is most people.

Locally, it's a CSV parser and a classifier. No credentials, no third party, no risk.

## Why a 2B model is the right engine

- **Merchant normalization is fuzzy string work at scale.** `SPOTIFY P34X9 STOCKHOLM`,
  `Spotify USA`, and `SPOTIFYUSA 8774` are one merchant. Rules alone break constantly;
  a 2B handles the messy tail. Thousands of tiny calls, zero marginal cost.
- **Category assignment is fixed-taxonomy classification**, not generation.
- **Recurrence detection is arithmetic, not AI** — see below.

## Architecture

```
CSV → parse (deterministic) → normalize merchants (2B) → group →
detect recurrence (deterministic) → detect anomalies (deterministic) → report
```

**Recurrence detection is pure math, never the model.** Group by normalized merchant,
look for regular intervals (monthly ≈ 28-31d, annual ≈ 365d ± 5, weekly, quarterly)
with consistent amounts. A model asked "is this recurring?" would be slower, less
accurate, and non-deterministic. The model's ONLY job is turning dirty merchant strings
into stable identities.

**Price-hike detection is the differentiating feature.** Same merchant, same cadence,
amount steps up and stays up. `$9.99 × 8 months → $14.99 × 4 months` = a 50% increase
nobody noticed. This is the thing users cannot see for themselves in a CSV, and it is
the demo that sells the tool.

## What it reports

| Finding | Detection |
|---|---|
| Active subscriptions | Regular interval + stable amount |
| **Price increases** | Amount steps up on an established recurrence |
| Zombie subscriptions | Recurring charge, no usage signal, long-running |
| Duplicate services | Multiple merchants in one category (3 music apps) |
| Free-trial conversions | First charge after a gap following a small/zero charge |
| Annual cost projection | Sum of detected recurrences, annualized |

## Privacy (a product feature, enforced in code)

- No network calls, ever. The tool should be verifiably offline — no HTTP client imported
  outside the localhost Ollama call.
- Input CSV is never copied, moved, or written elsewhere.
- Reports are written only where the user asks.
- `--no-llm` mode works with rules alone, degraded but functional, for the maximally paranoid.

## Deliverables

- CLI: `moneyleak statement.csv`
- Auto-detects common export formats (Chase, Amex, Wise, Revolut, generic date/desc/amount)
- `--json`, `--html` local report
- Ships a synthetic sample CSV so the tool is demoable without anyone's real data

## Honesty requirements

- Never claim to find everything. A CSV covers only the window exported.
- Show the evidence for every finding — the actual transactions, dates, and amounts —
  so the user can verify rather than trust. A confident wrong "you're wasting $400/yr"
  is worse than no tool.
- Distinguish detected-with-confidence from possible. Two charges is a guess; six is a pattern.
