import csv
import re
import sys
from decimal import Decimal, InvalidOperation
from datetime import datetime

from .models import Transaction, FormatSpec
from .formats import detect_format, wise_or_revolut


class FormatDetectionError(Exception):
    pass


def parse_csv(path: str):
    with open(path, encoding="utf-8-sig") as f:
        sample = f.read(2048)
        f.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=[",", ";", "\t", "|"])
            delimiter = dialect.delimiter
        except Exception:
            delimiter = ","

        reader = csv.reader(f, delimiter=delimiter)
        rows = list(reader)

    if not rows:
        raise FormatDetectionError("Empty CSV file")

    header = rows[0]
    format_spec = detect_format(header)
    if format_spec is None:
        raise FormatDetectionError(f"Unrecognized CSV headers: {header}")

    # WISE -> REVOLUT switch
    if format_spec.name.upper() == "WISE" and len(rows) > 1:
        temp_map = {}
        for idx, cell in enumerate(header):
            norm = cell.strip().lower()
            for pattern, col_key in format_spec.header_patterns:
                if re.match(pattern, norm, re.IGNORECASE):
                    temp_map[col_key] = idx
                    break
        date_idx = temp_map.get("date")
        if date_idx is not None and date_idx < len(rows[1]):
            date_cell = rows[1][date_idx]
            new_spec = wise_or_revolut(date_cell)
            if new_spec is not None:
                format_spec = new_spec

    col_index = {}
    for idx, cell in enumerate(header):
        norm = cell.strip().lower()
        for pattern, col_key in format_spec.header_patterns:
            if re.match(pattern, norm, re.IGNORECASE):
                col_index[col_key] = idx
                break

    transactions = []

    date_idx = col_index.get("date")
    # orchestrator fix: `or` treats index 0 as falsy, silently falling through
    # to "merchant" when description is the CSV's first column -- use an
    # explicit None check instead (see QUALITY-LOG.md).
    desc_idx = col_index.get("description")
    if desc_idx is None:
        desc_idx = col_index.get("merchant")
    amount_idx = col_index.get("amount")
    currency_idx = col_index.get("currency")

    type_col_key = getattr(format_spec, "type_col_key", None)
    type_idx = col_index.get(type_col_key) if type_col_key else None

    for line_number, row in enumerate(rows[1:], start=1):
        if not row or all(not c.strip() for c in row):
            continue
        if date_idx is None or amount_idx is None or desc_idx is None:
            continue
        if date_idx >= len(row) or amount_idx >= len(row) or desc_idx >= len(row):
            continue

        raw_amount = row[amount_idx].strip()
        cleaned = raw_amount.replace("$", "").replace(",", "").strip()
        try:
            parsed_amount = Decimal(cleaned)
        except (InvalidOperation, ValueError):
            print(
                f"Warning: skipping row {line_number}, unparseable amount: {raw_amount!r}",
                file=sys.stderr,
            )
            continue

        if type_col_key and type_idx is not None and type_idx < len(row):
            type_cell = row[type_idx].strip().upper()
            txn_type = "DEBIT" if type_cell in format_spec.type_debit_values else "CREDIT"
            amount = abs(parsed_amount)
        else:
            amount_sign = getattr(format_spec, "amount_sign", "")
            if amount_sign == "negative_is_debit":
                txn_type = "DEBIT" if parsed_amount < 0 else "CREDIT"
            elif amount_sign == "positive_is_debit":
                txn_type = "DEBIT" if parsed_amount > 0 else "REFUND"
            else:
                txn_type = "CREDIT"
            amount = abs(parsed_amount)

        date_str = row[date_idx].strip()
        parsed_date = None
        for fmt in [format_spec.date_format, "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"]:
            try:
                parsed_date = datetime.strptime(date_str, fmt).date()
                break
            except (ValueError, TypeError):
                continue
        if parsed_date is None:
            print(
                f"Warning: skipping row {line_number}, unparseable date: {date_str!r}",
                file=sys.stderr,
            )
            continue

        description = row[desc_idx].strip()
        currency = "USD"
        if currency_idx is not None and currency_idx < len(row):
            cur = row[currency_idx].strip()
            if cur:
                currency = cur

        transactions.append(
            Transaction(
                date=parsed_date,
                description=description,
                amount=amount,
                currency=currency,
                txn_type=txn_type,
                raw_merchant=description,
                source_format=format_spec.name,
                line_number=line_number,
            )
        )

    return transactions, format_spec
