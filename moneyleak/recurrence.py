from decimal import Decimal
from statistics import median, pstdev
from datetime import date

from .models import (
    IntervalType,
    Confidence,
    Transaction,
    MerchantGroup,
    Recurrence,
)


# Candidate periods: (period_days, jitter_days)
_CANDIDATE_PERIODS = [
    (IntervalType.WEEKLY, 7, 3),
    (IntervalType.MONTHLY, 30, 4),
    (IntervalType.QUARTERLY, 91, 7),
    (IntervalType.ANNUAL, 365, 5),
]


def detect_recurrences(
    group: MerchantGroup,
    *,
    min_occurrences: int = 2,
    amount_tolerance_pct: float = 0.05,
) -> list[Recurrence]:
    """Detect recurring charge patterns within a merchant's transaction group."""
    txns = sorted(group.transactions, key=lambda t: t.date)
    if len(txns) < min_occurrences:
        return []

    # Step 2: inter-arrival gaps in days between consecutive transactions.
    gaps = [
        (txns[i + 1].date - txns[i].date).days
        for i in range(len(txns) - 1)
    ]

    # Step 3: find the best candidate period by counting gaps within jitter tolerance.
    best_period: IntervalType | None = None
    best_jitter = 0
    best_hits = 0
    for interval_type, period, jitter in _CANDIDATE_PERIODS:
        hits = sum(1 for g in gaps if period - jitter <= g <= period + jitter)
        if hits > best_hits:
            best_hits = hits
            best_period = interval_type
            best_jitter = jitter

    if best_period is None or best_hits < min_occurrences - 1:
        return []

    # Step 4: segment the transaction list.
    threshold = 0
    for interval_type, period, jitter in _CANDIDATE_PERIODS:
        if interval_type == best_period:
            threshold = 2 * (period + jitter)
            break

    segments: list[list[Transaction]] = []
    current: list[Transaction] = [txns[0]]
    for i in range(1, len(txns)):
        gap = (txns[i].date - txns[i - 1].date).days
        if gap > threshold:
            segments.append(current)
            current = []
        current.append(txns[i])
    if current:
        segments.append(current)

    # Step 5: process each qualifying segment.
    results: list[Recurrence] = []
    for segment in segments:
        if len(segment) < min_occurrences:
            continue

        amounts = [t.amount for t in segment]
        seg_median = median(amounts)
        seg_stdev = pstdev(amounts) if len(amounts) > 1 else Decimal("0")

        # Build amount plateaus FIRST (orchestrator fix, real bug: ornith's
        # original code -- faithfully following the architect's own pseudocode
        # in raw/01-architecture-qwen38.md -- ran the amount-tolerance gate
        # against the whole segment's single global median BEFORE plateau
        # detection. A clean price hike (e.g. $9.99 x8 -> $12.99 x6) fails that
        # gate by construction: only the majority plateau clusters near the
        # overall median, so the segment was silently dropped and price-hike
        # detection -- the spec's explicitly-called-out differentiating
        # feature -- never ran. Verified against the sample fixture: Spotify's
        # planted price hike produced zero recurrences under the original
        # order. See QUALITY-LOG.md.)
        amount_segments: list[tuple[date, date, Decimal]] = []
        plateau_start = segment[0].date
        plateau_end = segment[0].date
        plateau_amount = segment[0].amount
        for t in segment[1:]:
            if abs(t.amount - plateau_amount) > plateau_amount * Decimal(str(amount_tolerance_pct)):
                amount_segments.append((plateau_start, plateau_end, plateau_amount))
                plateau_start = t.date
                plateau_amount = t.amount
            plateau_end = t.date
        amount_segments.append((plateau_start, plateau_end, plateau_amount))

        # Amount consistency check, now plateau-aware: require >= 70% of txns
        # to belong to a *stable* plateau (>= 2 occurrences at that amount).
        # This still rejects genuinely scattered merchants (e.g. "Amazon" with
        # unrelated one-off amounts, which forms mostly singleton plateaus)
        # while accepting a clean multi-plateau price hike.
        plateau_counts = []
        for pstart, pend, pamt in amount_segments:
            plateau_counts.append(sum(1 for t in segment if pstart <= t.date <= pend and t.amount == pamt))
        stable_count = sum(c for c in plateau_counts if c >= 2)
        if stable_count < len(segment) * 0.70:
            continue

        confidence = (
            Confidence.CONFIDENT if len(segment) >= 6 else Confidence.POSSIBLE
        )

        # median_interval_days must come from date gaps within THIS segment,
        # not from the amount median (orchestrator fix -- ornith's original
        # code assigned the amount median here, a field-mixup bug: see
        # QUALITY-LOG.md).
        seg_gaps = [
            (segment[i + 1].date - segment[i].date).days
            for i in range(len(segment) - 1)
        ]
        seg_interval_days = float(median(seg_gaps)) if seg_gaps else float(period)

        # orchestrator fix: report the CURRENT (most recent plateau) amount as
        # the recurrence's representative price, not the whole-segment median
        # -- for a hiked subscription the median can still land on the old
        # (stale) price, which would understate the honest current cost shown
        # in the active_subscription finding. See QUALITY-LOG.md.
        current_amount = amount_segments[-1][2] if amount_segments else seg_median

        results.append(
            Recurrence(
                canonical_merchant=group.canonical_merchant,
                interval_type=best_period,
                median_interval_days=seg_interval_days,
                amount=current_amount,
                amount_stdev=seg_stdev,
                first_date=segment[0].date,
                last_date=segment[-1].date,
                occurrences=len(segment),
                transactions=segment,
                confidence=confidence,
                amount_segments=amount_segments,
            )
        )

    return results
