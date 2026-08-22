"""Rule-based and LLM-backed merchant normalization for transaction descriptions."""

from __future__ import annotations

import json
import re
from typing import Any

from .llm_client import (
    JSONExtractionError,
    OllamaError,
    extract_json,
    ollama_generate,
)

# Trailing location / corporate-suffix tokens that carry no merchant meaning.
_TRAILING_TOKENS = (
    "STOCKHOLM",
    "LONDON",
    "PARIS",
    "BERLIN",
    "NEW YORK",
    "USA",
    "UK",
    "EU",
    "LTD",
    "LLC",
    "INC",
    "CORP",
    "GMBH",
    "AG",
    "PLC",
    "CO",
    "INTL",
)

# Reference-number suffix: 3+ digits at the end of the string.
# orchestrator fix: ornith's original threshold was 6+ digits, which misses
# the very common 4-digit store/terminal codes real bank exports append (e.g.
# "SPOTIFYUSA 8774"); verified against the sample fixture (see QUALITY-LOG.md).
_REF_RE = re.compile(r"\s*\d{3,}\s*$")

# Alphanumeric codes like "P1234X" (letter, digits, optional trailing letter).
_CODE_RE = re.compile(r"\b[A-Za-z]\d{3,}[A-Za-z]?\b")

# Phone-number-like tokens, e.g. "866-579-7172".
_PHONE_RE = re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")

_WHITESPACE_RE = re.compile(r"\s+")


def normalize_fallback(raw: str) -> str:
    """Rule-based normalization for ``--no-llm`` mode.

    Uppercases, strips reference numbers / codes / phone numbers / trailing
    location and corporate-suffix tokens, collapses whitespace, then title-cases
    the result.
    """
    text = raw.strip().upper()

    # Strip trailing reference numbers (6+ digits).
    text = _REF_RE.sub("", text)

    # Strip alphanumeric codes and phone-number-like tokens anywhere in text.
    text = _CODE_RE.sub(" ", text)
    text = _PHONE_RE.sub(" ", text)

    # Strip trailing location / corporate-suffix tokens.
    tokens = text.split()
    kept: list[str] = []
    for token in tokens:
        cleaned = token.strip(".,-")
        if cleaned in _TRAILING_TOKENS:
            continue
        kept.append(token)
    text = " ".join(kept)

    # Collapse whitespace.
    text = _WHITESPACE_RE.sub(" ", text).strip()

    # Title-case the result.
    return text.title()


def build_prompt(raw_strings: list[str]) -> str:
    """Build the LLM prompt for canonical merchant mapping."""
    payload = {"mappings": [{"raw": s, "canonical": None} for s in raw_strings]}
    raw_json = json.dumps(payload, ensure_ascii=False, indent=2)

    return (
        "You are a merchant normalization engine. Given a list of raw bank "
        "transaction description strings, map each to a single canonical "
        "merchant identity.\n"
        "Rules:\n"
        "- Strip location codes, reference numbers, and phone numbers.\n"
        "- Merge variants of the same brand into one canonical name.\n"
        "- Title-case the canonical name.\n"
        "- If a string is a fee, transfer, or non-merchant transaction, set its "
        "canonical value to null.\n\n"
        "Output ONLY a JSON object with no prose and no markdown fences, "
        "matching this schema exactly:\n"
        '{"mappings": [{"raw": "<exact raw string>", "canonical": "<name or null>"}]}\n\n'
        "Here are the raw strings to process:\n"
        f"{raw_json}"
    )


def normalize_merchants(
    raw_strings: list[str],
    *,
    use_llm: bool,
    model: str = "gemma4:e2b-mlx",
    base_url: str = "http://localhost:11434",
) -> dict[str, str]:
    """Normalize raw transaction strings into canonical merchant names.

    Deduplicates the input. When ``use_llm`` is False, applies rule-based
    normalization. When True, batches the strings (at most 40 per batch) and
    queries the LLM, falling back to rule-based normalization for any batch the
    LLM fails on so that no transaction is ever silently dropped.
    """
    distinct = sorted(set(raw_strings))

    if not use_llm:
        return {r: normalize_fallback(r) for r in distinct}

    results: dict[str, str] = {}
    chunk_size = 40

    for i in range(0, len(distinct), chunk_size):
        batch = distinct[i : i + chunk_size]
        try:
            raw_response = ollama_generate(
                build_prompt(batch), model=model, base_url=base_url
            )
            parsed = extract_json(raw_response)
            mappings: list[dict[str, Any]] = parsed.get("mappings", [])
            for entry in mappings:
                raw = entry.get("raw")
                canonical = entry.get("canonical")
                if raw is None:
                    continue
                if canonical:
                    results[raw] = canonical
                else:
                    results[raw] = normalize_fallback(raw)
        except (OllamaError, JSONExtractionError) as exc:
            # Loud failure for the batch, but never crash the whole run.
            print(f"Warning: LLM batch failed ({exc}); falling back to "
                  f"rule-based normalization for {len(batch)} string(s).")
            for raw in batch:
                results[raw] = normalize_fallback(raw)

        # orchestrator fix: the model's own docstring promises "never drop a
        # transaction silently", but the loop above only fills `results` for
        # entries the LLM actually included in its `mappings` array. Verified
        # against the sample fixture: gemma4:e2b-mlx's JSON response silently
        # omitted several input strings (e.g. "YOUTUBE PREMIUM") entirely --
        # not `canonical: null`, just absent -- which left them keyed by their
        # own raw string downstream and broke recurrence grouping. Backfill
        # any raw string this batch didn't cover (see QUALITY-LOG.md).
        for raw in batch:
            if raw not in results:
                results[raw] = normalize_fallback(raw)

    return results
