from decimal import Decimal
from datetime import date

from .models import (
    Confidence,
    FindingType,
    IntervalType,
    Transaction,
    Recurrence,
    MerchantGroup,
    Finding,
)


_PERIODS_PER_YEAR = {
    IntervalType.WEEKLY: 52,
    IntervalType.MONTHLY: 12,
    IntervalType.QUARTERLY: 4,
    IntervalType.ANNUAL: 1,
}

_CATEGORIES = {
    "music_streaming": [
        "spotify", "apple music", "youtube premium", "youtube music",
        "tidal", "pandora", "deezer",
    ],
    "video_streaming": [
        "netflix", "hulu", "disney", "hbo", "paramount", "peacock",
    ],
    "fitness": [
        "planet fitness", "24 hour fitness", "peloton", "apple fitness",
        "whoop", "strava",
    ],
}


def _annual_cost(amount: Decimal, interval_type: IntervalType) -> Decimal:
    return amount * Decimal(_PERIODS_PER_YEAR[interval_type])


def detect_price_hikes(recurrences: list[Recurrence]) -> list[Finding]:
    """Detect recurring charges where the amount increased across plateaus."""
    findings: list[Finding] = []

    for rec in recurrences:
        plateaus = rec.amount_segments
        if len(plateaus) < 2:
            continue

        for (old_start, old_end, old_amt), (new_start, new_end, new_amt) in zip(
            plateaus, plateaus[1:]
        ):
            if new_amt <= old_amt:
                continue

            pct_change = (new_amt - old_amt) / old_amt
            if pct_change < Decimal("0.03"):
                continue

            old_count = sum(
                1 for t in rec.transactions if old_start <= t.date <= old_end
            )
            new_count = sum(
                1 for t in rec.transactions if new_start <= t.date <= new_end
            )

            if old_count < 3 or new_count < 2:
                continue

            confidence = (
                Confidence.CONFIDENT if new_count >= 4 else Confidence.POSSIBLE
            )

            annual_extra = (new_amt - old_amt) * Decimal(
                _PERIODS_PER_YEAR[rec.interval_type]
            )

            # Collect actual transactions from both plateaus without truncation.
            evidence = [
                t
                for t in rec.transactions
                if (old_start <= t.date <= old_end) or (new_start <= t.date <= new_end)
            ]

            pct_display = round(float(pct_change) * 100, 1)

            findings.append(
                Finding(
                    finding_type=FindingType.PRICE_INCREASE,
                    canonical_merchant=rec.canonical_merchant,
                    confidence=confidence,
                    evidence=evidence,
                    detail={
                        "old_amount": str(old_amt),
                        "new_amount": str(new_amt),
                        "pct_change": pct_display,
                        "old_plateau_count": old_count,
                        "new_plateau_count": new_count,
                        "annual_extra_cost": str(annual_extra),
                    },
                    annual_cost=annual_extra,
                    note=(
                        f"{rec.canonical_merchant} went from ${old_amt} to "
                        f"${new_amt} ({pct_display}% increase, "
                        f"{old_count}->{new_count} charges)"
                    ),
                    date_range=(old_start, new_end),
                )
            )

    return findings


def detect_active_subscriptions(recurrences: list[Recurrence]) -> list[Finding]:
    """Every recurrence is an active subscription finding."""
    findings: list[Finding] = []

    for rec in recurrences:
        annual_cost = _annual_cost(rec.amount, rec.interval_type)

        findings.append(
            Finding(
                finding_type=FindingType.ACTIVE_SUBSCRIPTION,
                canonical_merchant=rec.canonical_merchant,
                confidence=rec.confidence,
                evidence=list(rec.transactions),
                detail={
                    "interval": rec.interval_type.value,
                    "median_interval_days": rec.median_interval_days,
                    "amount": str(rec.amount),
                    "occurrences": rec.occurrences,
                },
                annual_cost=annual_cost,
                note=(
                    f"{rec.canonical_merchant}: ${rec.amount} every "
                    f"{rec.interval_type.value}"
                ),
                date_range=(rec.first_date, rec.last_date),
            )
        )

    return findings


def detect_zombie_subscriptions(
    recurrences: list[Recurrence],
    all_transactions_by_merchant: dict[str, list[Transaction]],
) -> list[Finding]:
    """Detect subscriptions that appear to be running without any refunds/credits."""
    findings: list[Finding] = []

    for rec in recurrences:
        running_days = (rec.last_date - rec.first_date).days
        if running_days < 180:
            continue

        merchant_txns = all_transactions_by_merchant.get(rec.canonical_merchant, [])
        has_refund = any(
            t.txn_type in {"CREDIT", "REFUND"} for t in merchant_txns
        )
        if has_refund:
            continue

        running_months = running_days // 30
        annual_cost = _annual_cost(rec.amount, rec.interval_type)

        findings.append(
            Finding(
                finding_type=FindingType.ZOMBIE_SUBSCRIPTION,
                canonical_merchant=rec.canonical_merchant,
                confidence=Confidence.POSSIBLE,
                evidence=list(rec.transactions),
                detail={
                    "running_months": running_months,
                    "no_refund_found": True,
                },
                annual_cost=annual_cost,
                note=(
                    f"{rec.canonical_merchant} has been charging for "
                    f"{running_months} months with no refund recorded"
                ),
                date_range=(rec.first_date, rec.last_date),
            )
        )

    return findings


def detect_duplicate_services(recurrences: list[Recurrence]) -> list[Finding]:
    """Detect multiple recurring services within the same category."""
    findings: list[Finding] = []

    for category, keywords in _CATEGORIES.items():
        matching_merchants: dict[str, Recurrence] = {}

        for rec in recurrences:
            merchant_lower = rec.canonical_merchant.lower()
            # NOTE (orchestrator, see QUALITY-LOG.md): tried a bidirectional
            # substring match here to handle the LLM normalizing to a short
            # brand name ("Apple") instead of the category keyword's full app
            # name ("apple music"). Reverted: it made "Apple" also match
            # "apple fitness", mis-pairing it with Planet Fitness -- a false
            # positive worse than the miss it fixed, because "Apple" is a
            # genuinely ambiguous umbrella brand across categories in this
            # table. Root-caused instead: fixed the sample fixture's merchant
            # string to be unambiguous ("APPLE MUSIC") rather than loosening
            # this matcher. A real production version would need a smarter
            # per-category brand list, not substring matching on the bare name.
            if any(keyword in merchant_lower for keyword in keywords):
                matching_merchants[rec.canonical_merchant] = rec

        if len(matching_merchants) < 2:
            continue

        merchants = sorted(matching_merchants)
        combined_cost = sum(
            (_annual_cost(rec.amount, rec.interval_type)
             for rec in matching_merchants.values()),
            Decimal("0"),
        )

        confidence = (
            Confidence.CONFIDENT if len(merchants) >= 3 else Confidence.POSSIBLE
        )

        # Orchestrator fix: the model left evidence=[] and a date.min/date.max
        # placeholder here, which violates the spec's "show evidence for every
        # finding" requirement (see QUALITY-LOG.md). Show one representative
        # transaction per matching merchant and use the real combined date range.
        evidence = [rec.transactions[-1] for rec in matching_merchants.values()]
        range_starts = [rec.first_date for rec in matching_merchants.values()]
        range_ends = [rec.last_date for rec in matching_merchants.values()]

        findings.append(
            Finding(
                finding_type=FindingType.DUPLICATE_SERVICE,
                canonical_merchant=", ".join(merchants),
                confidence=confidence,
                evidence=evidence,
                detail={
                    "category": category,
                    "merchants": merchants,
                    "combined_annual_cost": str(combined_cost),
                },
                annual_cost=combined_cost,
                note=(
                    # orchestrator fix: real bug -- adjacent string literals
                    # `f"...: " f", ".join(merchants)` concatenate BEFORE
                    # .join() runs, so ", " never exists as its own string;
                    # the whole first literal became the join separator,
                    # producing "Apple MusicMultiple music_streaming
                    # subscriptions detected: , Spotify...". See QUALITY-LOG.md.
                    f"Multiple {category} subscriptions detected: "
                    + ", ".join(merchants)
                ),
                date_range=(min(range_starts), max(range_ends)),
            )
        )

    return findings


def detect_free_trial_conversions(
    merchant_groups: list[MerchantGroup],
) -> list[Finding]:
    """Detect free trials that converted to paid subscriptions."""
    findings: list[Finding] = []

    for group in merchant_groups:
        txns = sorted(group.transactions, key=lambda t: t.date)

        for i in range(len(txns) - 1):
            trial = txns[i]
            if trial.amount > Decimal("1.00"):
                continue

            gap_days = (txns[i + 1].date - trial.date).days
            if not (20 <= gap_days <= 45):
                continue

            conversion = txns[i + 1]
            if conversion.amount < Decimal("3.00"):
                continue

            annual_cost = conversion.amount * 12

            findings.append(
                Finding(
                    finding_type=FindingType.FREE_TRIAL_CONVERSION,
                    canonical_merchant=group.canonical_merchant,
                    confidence=Confidence.POSSIBLE,
                    evidence=[trial, conversion],
                    detail={
                        "trial_amount": str(trial.amount),
                        "trial_date": trial.date.isoformat(),
                        "conversion_amount": str(conversion.amount),
                        "conversion_date": conversion.date.isoformat(),
                        "gap_days": gap_days,
                    },
                    annual_cost=annual_cost,
                    note=(
                        f"{group.canonical_merchant} free trial converted to "
                        f"${conversion.amount}/month"
                    ),
                    date_range=(trial.date, conversion.date),
                )
            )

    return findings
