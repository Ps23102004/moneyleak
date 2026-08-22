"""Orchestrator-authored (not model-generated) CLI wiring."""
import argparse
import pathlib
import sys

from .pipeline import run, DEFAULT_MODEL
from .render_json import render_json
from .render_html import render_html

SAMPLE_CSV = pathlib.Path(__file__).resolve().parent.parent / "sample" / "sample_transactions.csv"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="moneyleak", description="Find the money quietly leaving your account.")
    p.add_argument("csv_path", nargs="?", default=None,
                    help="Path to a bank/card CSV export. Omit to run the bundled sample.")
    p.add_argument("--json", action="store_true", help="Print the full report as JSON to stdout.")
    p.add_argument("--html", nargs="?", const="moneyleak_report.html", default=None, metavar="FILE",
                    help="Write a standalone HTML report (default: moneyleak_report.html).")
    p.add_argument("--no-llm", action="store_true", help="Skip Ollama; use regex fallback for merchant normalization.")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model name (default: {DEFAULT_MODEL}).")
    p.add_argument("--ollama-url", default="http://localhost:11434", help="Ollama base URL.")
    p.add_argument("--min-occurrences", type=int, default=2, help="Override recurrence minimum (default: 2).")
    p.add_argument("-v", "--verbose", action="store_true", help="Print stage-by-stage progress to stderr.")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    csv_path = args.csv_path or str(SAMPLE_CSV)
    if not pathlib.Path(csv_path).exists():
        print(f"Error: file not found: {csv_path}", file=sys.stderr)
        return 1

    if args.verbose:
        print(f"Analyzing {csv_path} (llm={'off' if args.no_llm else args.model}) ...", file=sys.stderr)

    try:
        report = run(
            csv_path,
            use_llm=not args.no_llm,
            model=args.model,
            ollama_url=args.ollama_url,
            min_occurrences=args.min_occurrences,
        )
    except Exception as exc:  # noqa: BLE001 -- top-level CLI boundary
        print(f"Error: {exc}", file=sys.stderr)
        return 3

    if args.html:
        pathlib.Path(args.html).write_text(render_html(report))
        # confirmation goes to stderr so `--json --html` still emits clean JSON on stdout
        print(f"Report written to {args.html}", file=sys.stderr)

    if args.json:
        print(render_json(report))
    elif not args.html:
        # human-readable summary
        print(f"moneyleak report for {csv_path}")
        print(f"  {report.csv_row_count} transactions, {report.csv_date_range[0]} to {report.csv_date_range[1]}")
        print(f"  Total estimated annual leak: {report.total_annual_leak} {report.currency}\n")
        for f in report.findings[:10]:
            print(f"  [{f.confidence.value:>9}] {f.finding_type.value:<22} {f.note}")
        if report.caveats:
            print("\nCaveats:")
            for c in report.caveats:
                print(f"  - {c}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
