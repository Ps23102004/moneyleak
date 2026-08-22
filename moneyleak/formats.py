from .models import FormatSpec

CHASE = FormatSpec(
    name="Chase",
    header_patterns=[
        (r"^transaction date$", "date"),
        (r"^(description|transaction description|merchant)$", "description"),
        (r"^amount$", "amount"),
        (r"^type$", "txn_type"),
    ],
    amount_sign="negative_is_debit",
    date_format="%m/%d/%Y",
    type_col_key="Type",
    type_debit_values=frozenset({"DEBIT", "SALE"}),
)

AMEX = FormatSpec(
    name="Amex",
    header_patterns=[
        (r"^transaction date$", "date"),
        (r"^(description|transaction description|merchant)$", "description"),
        (r"^amount$", "amount"),
        (r"^type$", "txn_type"),
    ],
    amount_sign="negative_is_debit",
    date_format="%m/%d/%Y",
    type_col_key="Type",
    type_debit_values=frozenset({"DEBIT"}),
)

WISE = FormatSpec(
    name="Wise",
    header_patterns=[
        (r"^date$", "date"),
        (r"^(description|transaction description|merchant)$", "description"),
        (r"^amount$", "amount"),
        (r"^currency$", "currency"),
    ],
    amount_sign="positive_is_debit",
    date_format="%Y-%m-%d",
    type_col_key=None,
    type_debit_values=frozenset(),
)

REVOLUT = FormatSpec(
    name="Revolut",
    header_patterns=[
        (r"^date$", "date"),
        (r"^(description|transaction description|merchant)$", "description"),
        (r"^amount$", "amount"),
        (r"^currency$", "currency"),
    ],
    amount_sign="positive_is_debit",
    date_format="%d/%m/%Y",
    type_col_key=None,
    type_debit_values=frozenset(),
)

GENERIC = FormatSpec(
    name="Generic",
    header_patterns=[
        (r"^date$", "date"),
        (r"^(description|merchant)$", "description"),
        (r"^amount$", "amount"),
    ],
    amount_sign="negative_is_debit",
    date_format="%Y-%m-%d",
    type_col_key=None,
    type_debit_values=frozenset(),
)

FORMATS = [CHASE, AMEX, WISE, REVOLUT, GENERIC]


def detect_format(header_row: list[str]) -> FormatSpec | None:
    normalized = [h.strip().lower() for h in header_row]

    if (
        "transaction date" in normalized
        and "description" in normalized
        and "amount" in normalized
        and "type" in normalized
    ):
        return CHASE

    if "transaction date" in normalized and "transaction description" in normalized:
        return AMEX

    if (
        "date" in normalized
        and "description" in normalized
        and "amount" in normalized
        and "currency" in normalized
    ):
        return WISE

    if (
        "date" in normalized
        and "amount" in normalized
        and ("description" in normalized or "merchant" in normalized)
    ):
        return GENERIC

    return None


def wise_or_revolut(first_data_date: str) -> FormatSpec:
    from datetime import datetime

    try:
        dt = datetime.strptime(first_data_date, "%d/%m/%Y")
        if dt.day > 12:
            return REVOLUT
    except ValueError:
        pass
    return WISE
