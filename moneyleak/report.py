import datetime
import json
from typing import List, Tuple, Optional
from decimal import Decimal

# Assuming moneyleak.models exists and is importable
from .models import Report, FindingType, Transaction, Finding

def build_report(
    findings: List[Finding],
    csv_transactions: List[Transaction],
    formats_detected: List[str],
    *,
    currency: str = "USD",
    llm_used: bool = False,
    llm_model: Optional[str] = None,
) -> Report:
    """
    Builds a comprehensive Report object from raw findings and transaction data.
    """
    # 1. Sort findings by annual_cost descending.
    sorted_findings = sorted(findings, key=lambda f: f.annual_cost, reverse=True)

    # 2. Compute total_annual_leak
    # Only sum ACTIVE_SUBSCRIPTION and PRICE_INCREASE findings
    # orchestrator fix: bare sum() on an empty generator returns int 0, not
    # Decimal("0") -- that mismatched type then breaks render_json's
    # isinstance(Decimal) formatting when there are zero findings (see
    # QUALITY-LOG.md).
    total_annual_leak = sum(
        (f.annual_cost for f in sorted_findings
         if f.finding_type in (FindingType.ACTIVE_SUBSCRIPTION, FindingType.PRICE_INCREASE)),
        Decimal("0"),
    )

    # 3. csv_date_range
    if csv_transactions:
        dates = [t.date for t in csv_transactions]
        csv_date_range = (min(dates), max(dates))
    else:
        # Use None, None if no transactions were provided
        csv_date_range = (None, None)

    # 4. generated_at
    # Use datetime.datetime.now(datetime.timezone.utc)
    generated_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 5. Build caveats
    caveats = []
    
    # Base caveat
    if csv_date_range[0] is not None:
        caveats.append(
            f"This analysis covers only the transactions in the supplied CSV, from {csv_date_range[0].isoformat()} to {csv_date_range[1].isoformat()}. It cannot see charges outside this window."
        )
    else:
        caveats.append("Warning: No transactions were provided in the CSV file.")

    # Zombie subscription check
    if any(f.finding_type == FindingType.ZOMBIE_SUBSCRIPTION for f in sorted_findings):
        caveats.append("Zombie-subscription detection is a heuristic: it flags long-running recurring charges with no refund/credit seen in this CSV. It cannot know if you still use the service.")

    # LLM usage check
    if not llm_used:
        caveats.append("Running in --no-llm mode: merchant names were normalized with regex rules only, which is less accurate than the LLM path for messy merchant strings.")

    # 6. Return Report
    return Report(
        findings=sorted_findings,
        total_annual_leak=total_annual_leak,
        currency=currency,
        csv_date_range=csv_date_range,
        csv_row_count=len(csv_transactions),
        formats_detected=formats_detected,
        llm_used=llm_used,
        llm_model=llm_model,
        generated_at=generated_at,
        caveats=caveats
    )
