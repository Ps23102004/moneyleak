"""Minimal regression check against the planted patterns in the sample CSV.
No framework: plain asserts, run with `python3 tests/test_pipeline.py`.
Runs --no-llm by default (fast, no Ollama dependency for CI); pass --llm to
exercise the real gemma4:e2b-mlx path this was verified against."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from moneyleak.pipeline import run  # noqa: E402

SAMPLE = pathlib.Path(__file__).resolve().parent.parent / "sample" / "sample_transactions.csv"


def main():
    use_llm = "--llm" in sys.argv
    report = run(str(SAMPLE), use_llm=use_llm)
    types = {f.finding_type.value for f in report.findings}
    merchants = {f.canonical_merchant for f in report.findings}

    # noise merchants must never be flagged
    noise_words = ("trader joe", "whole foods", "shell", "chevron", "amazon",
                    "uber eats", "doordash", "starbucks", "target", "cvs",
                    "rei", "best buy", "parking", "airline", "payroll")
    for m in merchants:
        assert not any(w in m.lower() for w in noise_words), f"false positive: {m}"

    if use_llm:
        # only meaningful with real merchant-normalization; regex fallback
        # can't merge dirty variants into one identity (documented limitation)
        assert "price_increase" in types, "missed the planted Spotify price hike"
        assert "duplicate_service" in types, "missed the planted duplicate music services"
        assert "free_trial_conversion" in types, "missed the planted Audible free trial"
        assert any("Netflix" in m for m in merchants), "missed the clean Netflix subscription"

    assert "zombie_subscription" in types, "missed the planted long-running Planet Fitness charge"
    assert report.csv_row_count == 149
    print(f"OK: {len(report.findings)} findings, {len(types)} finding types, "
          f"total_annual_leak={report.total_annual_leak} (llm={use_llm})")


if __name__ == "__main__":
    main()
