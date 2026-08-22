"""Data model for moneyleak. Sourced verbatim from the qwen3.8:27b-mlx architecture
plan (raw/01-architecture-qwen38.md) -- this is the architect's own deliverable,
not hand-authored by the orchestrator. Untouched except for import fixups."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional


class IntervalType(Enum):
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    ANNUAL = "annual"
    UNKNOWN = "unknown"


class Confidence(Enum):
    CONFIDENT = "confident"   # >= 6 occurrences
    POSSIBLE = "possible"     # 2-5 occurrences


class FindingType(Enum):
    ACTIVE_SUBSCRIPTION = "active_subscription"
    PRICE_INCREASE = "price_increase"
    ZOMBIE_SUBSCRIPTION = "zombie_subscription"
    DUPLICATE_SERVICE = "duplicate_service"
    FREE_TRIAL_CONVERSION = "free_trial_conversion"


@dataclass(frozen=True)
class Transaction:
    date: date
    description: str          # raw, as it appears in CSV
    amount: Decimal           # always positive; sign stripped at parse time
    currency: str             # e.g. "USD", "GBP"; default "USD"
    txn_type: str             # "DEBIT", "CREDIT", "FEE", "REFUND" -- raw string
    raw_merchant: str         # the description field before normalization
    source_format: str        # "chase" | "amex" | "wise" | "revolut" | "generic"
    line_number: int          # 1-based CSV line, for evidence traceability


@dataclass
class MerchantGroup:
    canonical_merchant: str
    raw_variants: list[str]
    transactions: list[Transaction]  # sorted by date ascending


@dataclass
class Recurrence:
    canonical_merchant: str
    interval_type: IntervalType
    median_interval_days: float
    amount: Decimal           # representative (median) amount
    amount_stdev: Decimal
    first_date: date
    last_date: date
    occurrences: int
    transactions: list[Transaction]
    confidence: Confidence
    amount_segments: list[tuple] = field(default_factory=list)
    # (start_date, end_date, amount) -- one segment per "stable plateau"


@dataclass
class Finding:
    finding_type: FindingType
    canonical_merchant: str
    confidence: Confidence
    evidence: list[Transaction]
    detail: dict
    annual_cost: Decimal
    note: str
    date_range: tuple


@dataclass
class Report:
    findings: list[Finding]
    total_annual_leak: Decimal
    currency: str
    csv_date_range: tuple
    csv_row_count: int
    formats_detected: list[str]
    llm_used: bool
    llm_model: Optional[str]
    generated_at: str
    caveats: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FormatSpec:
    name: str
    header_patterns: list[tuple]   # (regex, column_key)
    amount_sign: str               # "negative_is_debit" | "positive_is_debit"
    date_format: str
    type_col_key: Optional[str] = None
    type_debit_values: frozenset = frozenset()
