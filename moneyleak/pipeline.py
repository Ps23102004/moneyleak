"""Orchestrator-authored (not model-generated): wires the model-written modules
into the CSV -> parse -> normalize -> group -> recurrence -> anomalies -> report
pipeline described in SPEC.md / raw/01-architecture-qwen38.md."""
from collections import defaultdict

from .csv_parser import parse_csv
from .normalize import normalize_merchants
from .models import MerchantGroup, Report
from .recurrence import detect_recurrences
from .anomalies import (
    detect_active_subscriptions,
    detect_price_hikes,
    detect_zombie_subscriptions,
    detect_duplicate_services,
    detect_free_trial_conversions,
)
from .report import build_report

DEFAULT_MODEL = "gemma4:e2b-mlx"  # spec: the 2B model is the shipped runtime engine


def run(
    csv_path: str,
    *,
    use_llm: bool = True,
    model: str = DEFAULT_MODEL,
    ollama_url: str = "http://localhost:11434",
    min_occurrences: int = 2,
) -> Report:
    transactions, format_spec = parse_csv(csv_path)
    debit_txns = [t for t in transactions if t.txn_type == "DEBIT"]

    mapping = normalize_merchants(
        [t.raw_merchant for t in debit_txns],
        use_llm=use_llm,
        model=model,
        base_url=ollama_url,
    )

    def canon(t):
        return mapping.get(t.raw_merchant, t.raw_merchant)

    debit_groups: dict[str, list] = defaultdict(list)
    for t in debit_txns:
        debit_groups[canon(t)].append(t)

    merchant_groups = [
        MerchantGroup(
            canonical_merchant=name,
            raw_variants=sorted({t.raw_merchant for t in txns}),
            transactions=sorted(txns, key=lambda t: t.date),
        )
        for name, txns in debit_groups.items()
    ]

    # all_by_merchant includes CREDIT/REFUND rows too -- zombie detection needs
    # to see refund signals that detect_recurrences (debit-only) never sees.
    all_by_merchant: dict[str, list] = defaultdict(list)
    for t in transactions:
        all_by_merchant[canon(t)].append(t)

    recurrences = []
    for group in merchant_groups:
        recurrences.extend(detect_recurrences(group, min_occurrences=min_occurrences))

    findings = []
    findings += detect_active_subscriptions(recurrences)
    findings += detect_price_hikes(recurrences)
    findings += detect_zombie_subscriptions(recurrences, dict(all_by_merchant))
    findings += detect_duplicate_services(recurrences)
    findings += detect_free_trial_conversions(merchant_groups)

    return build_report(
        findings,
        transactions,
        [format_spec.name],
        llm_used=use_llm,
        llm_model=model if use_llm else None,
    )
