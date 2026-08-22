# 💸 moneyleak

**moneyleak** is a privacy-focused CLI tool designed to analyze your financial transaction statements and quietly find money that might be leaving your account—often unnoticed. It operates entirely on your local machine, ensuring your sensitive data never leaves your computer.

We help you identify recurring charges, price increases, and subscription traps that are silently draining your bank account.

## 🚀 Features

*   **Local Processing:** Zero network calls are made unless explicitly configured to use a local LLM service (like Ollama).
*   **Advanced Detection:** Uses heuristics to find active subscriptions, price hikes, and zombie/duplicate services.
*   **Multiple Outputs:** Generate detailed reports in JSON or human-readable HTML.
*   **Privacy First:** Your CSV file is never uploaded or shared.

## Why this doesn't already exist

Every competitor in this category (Rocket Money, Copilot, the old Mint/Truebill
lineage) is a SaaS that wants your banking credentials via Plaid. That's a trust
barrier most people won't cross just to find out if a subscription quietly went up
in price. The whole category is closed to anyone unwilling to hand over live bank
access — which is most people. Run locally against a CSV export instead, and there
are no credentials, no third party, and no risk: it's a parser and a classifier.

## Architecture

```
CSV -> parse (deterministic) -> normalize merchants (2B) -> group ->
detect recurrence (deterministic) -> detect anomalies (deterministic) -> report
```

Recurrence and price-hike detection are pure arithmetic — grouping by normalized
merchant and looking for regular intervals with stable (or stepped-up) amounts —
never the model. The 2B's only job is turning dirty merchant strings
(`SPOTIFY P34X9 STOCKHOLM`, `Spotify USA`, `SPOTIFYUSA 8774`) into one stable
identity so the arithmetic has something clean to group on.

## ⚙️ Installation and Usage

### Prerequisites
You need Python 3.11 or newer.

### Running the Tool
The tool is designed to be run as a module.

```bash
# Basic usage: run against a CSV and print to stdout
python -m moneyleak statement.csv
```

### CLI Flags

| Flag | Description | Example |
| :--- | :--- | :--- |
| `--json` | Output the full analysis in structured JSON format. | `python -m moneyleak data.csv --json` |
| `--html [file]` | Output the analysis to a specified HTML file. | `python -m moneyleak data.csv --html report.html` |
| `--no-llm` | Disable LLM-based merchant name normalization, running in a faster, regex-only mode. | `python -m moneyleak data.csv --no-llm` |
| `--model [name]` | Specify the name of the local Ollama model to use (default: `gemma4:e2b-mlx`, a small 2B-class model). | `python -m moneyleak data.csv --model gemma4:e2b-mlx` |
| `--ollama-url [url]` | Specify the base URL for the local Ollama service. | `python -m moneyleak data.csv --ollama-url http://127.0.0.1:11434` |

## 🔒 Privacy Guarantee

**moneyleak** is designed with maximum privacy in mind.
*   **No Cloud Uploads:** The CSV file is processed entirely locally.
*   **Local LLM Only:** If LLM features are used, they must be configured to communicate with a local service (e.g., Ollama running on `localhost`).

## 💡 Example Walkthrough

A synthetic demo/test-fixture CSV ships at `sample/sample_transactions.csv` (planted patterns: a
clean subscription, a mid-series price hike, a free-trial conversion, three duplicate music
services, a long-running "zombie" charge, and unrelated noise transactions that must NOT be
flagged). Run with no CSV argument to use it automatically, or point at it explicitly:

```bash
python -m moneyleak                                                    # uses the bundled sample
python -m moneyleak sample/sample_transactions.csv --html report.html  # explicit path + HTML report
```

Open `my_leak_report.html` in your browser to see the detailed findings, the total estimated annual leakage, and a list of supporting transaction evidence for each finding.

## Measured results

Against the 149-row synthetic sample statement: **all 6 finding types detected**,
including a correctly-quantified 30% price hike ($9.99 -> $12.99, 8 charges then 6),
with **zero false positives** on the 35 unrelated noise transactions mixed in.
Full run (with the local model) takes 14–18s per CSV; `--no-llm` mode runs the same
statement in 0.08s, trading merchant-name normalization for speed.

## Limitations

- A CSV only covers the window it was exported for — the tool never claims to find
  *everything*, only what's visible in what you gave it.
- `--no-llm` mode is faster but weaker: merchant strings that need fuzzy
  normalization to group correctly (typos, varying suffixes) may not get grouped.
- Every finding shows its supporting transactions so you can verify rather than
  trust — a confident wrong "you're wasting $400/yr" is worse than no tool.

## License

MIT — see [LICENSE](LICENSE).
