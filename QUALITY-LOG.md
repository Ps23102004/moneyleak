# QUALITY-LOG

Every correction made to a model's raw output during integration, in the order found.
Raw, unedited model outputs live in `raw/*.md` (verbatim generations) and `raw/*.stats.json`
(timing/tok-per-sec). This log is the actual measurement the exercise is after -- what needed
fixing, not just what got shipped.

Failed/aborted attempts: `raw/04-museglimmer-prompt.md` was killed mid-generation (see report,
"muse-glimmer swap-thrash incident") and re-run as two smaller prompts (`04a-*`, `04b-*`).

---

## ornith:1.5-35b-a3b-gguf -- recurrence.py / anomalies.py

1. **`recurrence.py` -- price-hike-killing bug (the big one).** The amount-tolerance gate ran
   against the segment's single global median *before* plateau detection, faithfully
   implementing the architect's own pseudocode (`raw/01-architecture-qwen38.md` step 4). A clean
   price hike (Spotify: $9.99 x8 -> $12.99 x6) fails that gate by construction -- only the
   majority plateau (8/14 = 57%) clusters within 5% of the whole-segment median, under the 70%
   bar -- so the entire recurrence was silently dropped and **price-hike detection, the spec's
   explicitly-named differentiating feature, produced zero output** on the demo data. Fixed by
   reordering: build plateaus first, then require 70% of transactions belong to a *stable*
   plateau (>=2 occurrences at that amount) rather than clustering near one global median. This
   still rejects genuinely scattered merchants (mostly-singleton plateaus) while accepting a
   multi-plateau hike. Verified end-to-end: Spotify's price hike is now detected correctly
   (8->6 charges, $9.99->$12.99, 30% increase, $36.00/yr extra).
2. **`recurrence.py` -- field-mixup bug.** `median_interval_days` was assigned the *amount*
   median (`seg_median`, a Decimal), not a days-between-charges median -- a straight
   copy-paste/variable-reuse mistake. Fixed to compute the median of in-segment date gaps.
3. **`recurrence.py` -- dead/unreachable code.** A `threshold = ...` line was computed then
   immediately overwritten by the very next loop; harmless but confusing. Removed the first
   assignment.
4. **`recurrence.py` -- stale/current-price bug.** `Recurrence.amount` was the whole-segment
   median, which for a hiked subscription can land on the *old* price rather than what the user
   is actually paying now. Changed to the most recent plateau's amount.
5. **`anomalies.py` -- dead reasoning artifact.** `detect_price_hikes` computed `evidence` once
   with an obviously wrong expression (`t.date in list(range(ordinal, ordinal+1))` -- comparing a
   `date` to a list of ints, always False) and then immediately recomputed it correctly on the
   next line. The first (broken, unused) assignment was leftover chain-of-thought left in the
   code. Removed it; harmless at runtime since it was overwritten, but confusing to read.
6. **`anomalies.py` -- spec violation: `detect_duplicate_services` shipped `evidence=[]` and
   `date_range=(date.min, date.max)`** -- placeholders that directly violate SPEC.md's
   non-negotiable "show evidence for every finding." Fixed to populate one representative
   transaction per matching merchant and the real min/max date range across the matched
   recurrences.
7. **`anomalies.py` -- string-literal-concatenation bug.** The duplicate-service `note` field was
   built as `f"Multiple {category} subscriptions detected: " f", ".join(merchants)`. Adjacent
   string literals concatenate *before* `.join()` runs, so `", "` never existed as its own
   string -- the whole first literal became the join separator, producing garbled output like
   `"Apple MusicMultiple music_streaming subscriptions detected: , Spotify..."`. Fixed with an
   explicit `+`.
8. **`anomalies.py` -- category-matching design gap (tried a fix, reverted it).** Real canonical
   merchant names from the LLM path are short brand names ("Apple"), but the category keyword
   list uses full app names ("apple music"), so `keyword in merchant_lower` only matches when the
   merchant string happens to be the longer one. First attempt: bidirectional substring match.
   That introduced a worse bug -- "Apple" also matched "apple fitness", mis-pairing it with
   Planet Fitness as a false-positive fitness duplicate, because "Apple" is a genuinely ambiguous
   umbrella brand in this category table. Reverted the matcher; fixed the *sample fixture*
   instead (see below) rather than loosening detection logic in a way that manufactures false
   positives. Noted as an open limitation: a real deployment would need per-category brand lists,
   not bare substring matching.

Rating: **7/10**. The two arithmetic/aggregation modules (recurrence, anomalies) are the
correctness-critical core of the spec, and this model got the *shape* of every algorithm right on
the first pass -- segmenting by gap, clustering periods, computing confidence tiers, all matched
the architecture spec closely. But one of the six bugs above (#1) silently killed the single
feature the spec calls "the demo that sells the tool," and would not have been caught without
running the tool against real planted data, not just reading the code. `think:false, temp:0.0`
worked exactly as the prior build's lesson said -- no runaway, no wasted context, clean single-pass
output both times (167s and 82s).

## ornith:1.5-35b-a3b-gguf -- llm_client.py / normalize.py

No corrections needed to `llm_client.py`'s `extract_json`/`ollama_generate` -- fence-stripping,
brace-slicing fallback, and loud `JSONExtractionError` with a response snippet were all written
correctly and match the "never silently swallow a parse failure" requirement exactly as asked.

One integration-level bug found in `normalize.py`'s `normalize_merchants`, not visible from
reading the code alone -- only surfaced by running the actual LLM against the sample CSV:

9. **Silent coverage gap.** The function's own docstring promises "never drop a transaction
   silently," and the code correctly falls back to `normalize_fallback` when the LLM returns
   `canonical: null` for a raw string. But it does *not* handle the LLM's JSON response simply
   *omitting* a raw string from its `mappings` array entirely -- gemma4:e2b-mlx's actual response
   dropped several inputs (e.g. "YOUTUBE PREMIUM", "STARBUCKS #2231") outright, not as `null`, just
   absent. Those strings were never written to `results` at all, so the pipeline's
   `mapping.get(raw, raw)` fallback used the *raw string itself* as the canonical identity --
   silently breaking merchant grouping for anything the LLM's response happened to skip. Fixed by
   backfilling any batch member missing from `results` after each batch, same as the
   already-correct exception-path fallback.

Rating: **9/10**. This is the highest-quality single generation of the whole exercise: clean,
defensive, correctly anticipated the exact failure mode called out in the brief (markdown-fenced
JSON), and the one real bug found (#9) is a genuine edge case in the LLM's own output completeness
that no amount of code review would have caught -- it only showed up by actually running the
2B model against real data. 82 seconds, single pass, no retries.

## muse-glimmer:30b-mlx -- csv_parser.py / formats.py

**Process note:** the original combined prompt (both files in one call) caused a real
swap-thrash incident -- 18+ minutes past prompt-processing with the runner at 9.2% CPU, 23GB RSS,
16GB compressed, ~200MB free physical on a 36GB machine. Killed and verified via `ps` (not
`/api/ps`, which is unreliable per the brief) that the process was gone; memory recovered to 23GB
free within seconds, confirming genuine thrash rather than a hang. Re-split into two smaller
prompts (`formats.py` alone, then `csv_parser.py` alone); both completed cleanly without repeat
thrash, though `csv_parser.py` alone still ran the free-memory margin down to ~0.1-1GB
intermittently for its ~7 minutes -- workable, but this model's memory footprint on a 36GB machine
is tight even for a single file at a time.

10. **`csv_parser.py` -- falsy-zero bug.** `desc_idx = col_index.get("description") or
    col_index.get("merchant")` uses Python's `or`, which treats index `0` as falsy. If
    "description" happens to be the CSV's first column (a completely normal, common case), this
    silently falls through to "merchant" instead, using the wrong column or `None`. Fixed with an
    explicit `is None` check.

No other functional bugs found. `formats.py` (the smaller, split-out prompt) needed zero
corrections -- the five `FormatSpec` definitions, the priority-ordered `detect_format`, and
`wise_or_revolut` all matched the spec exactly.

Rating: **7/10** for the code itself (one real bug, otherwise correct and reasonably defensive --
stderr warnings on unparseable rows, BOM handling, delimiter sniffing with fallback, CREDIT rows
preserved rather than dropped as instructed). Separately docked for the operational risk: this
model's memory behavior on a 36GB machine required active intervention (kill + retry + smaller
prompts) to get a clean run, which the other four models never needed.

## gemma4:e4b-mlx -- report.py / render_json.py / render_html.py / README.md

11. **`render_json.py` -- crash bug, missing import.** `_json_safe` checks `isinstance(obj,
    Enum)` as its first branch, but `Enum` was never imported (only `Any, Dict, List, Tuple` from
    `typing` and three names from `.models`). This is not a stylistic nit -- calling
    `render_json()` on any real report raises `NameError: name 'Enum' is not defined` immediately,
    a hard crash on the very first `--json` invocation. Fixed by adding `from enum import Enum`.
12. **`render_json.py` -- crash bug, unconverted `date` tuples.** `finding.date_range` and
    `report.csv_date_range` (both `tuple[date, date]`) were placed directly into the output dict
    without running through `_json_safe`, even though `_json_safe` exists specifically to handle
    this. `json.dumps` cannot serialize a raw `datetime.date`, so this also crashes on first use --
    `TypeError: Object of type date is not JSON serializable`. Fixed by wrapping both in
    `_json_safe(...)`.
13. **`render_json.py` -- leftover reasoning artifact.** `serialize_transaction` built an unused
    `evidence_list` variable and left four paragraphs of comments narrating the model's own
    uncertainty about whether evidence-capping was its job or the caller's ("We need the full list
    of transactions... We will assume... If we were to strictly follow the requirement..."),
    before falling through to a correct implementation anyway. Removed the dead code and the
    visible-thinking comments; the caller (`serialize_finding`) already caps evidence correctly.
14. **`render_html.py` -- logic bug, wrong-type comparison.** `confidence_class = "confident" if
    finding.confidence == "confident" else "possible"` compares a `Confidence` enum member to a
    string, which is always `False` -- so *every* finding rendered with the gray "possible" badge
    regardless of actual confidence, directly undermining the spec's "distinguish confident from
    possible" honesty requirement in the one output format meant for a human to actually read.
    Fixed to `finding.confidence.value`.
15. **`report.py` -- empty-report type bug.** `total_annual_leak = sum(f.annual_cost for f in ...)`
    returns Python `int 0` (not `Decimal("0")`) when there are no qualifying findings, which would
    then fail `render_json`'s `isinstance(Decimal)` formatting path for a report with zero
    findings. Fixed by passing `Decimal("0")` as `sum()`'s start value. (Low-severity -- our demo
    data always produces findings -- but a real "clean" statement with nothing to report would
    have hit this.)
16. **README.md** -- example used a placeholder model name (`llama3`) that doesn't exist in this
    setup; corrected to the tool's actual default (`gemma4:e2b-mlx`) and to reference the real
    bundled sample path.

Rating: **5/10**. Fastest model by far (59 tok/s, 87s for four files) and the actual algorithm
logic (dedup rule for `total_annual_leak`, evidence capping, HTML structure/escaping) was
implemented correctly and followed the prompt's spec closely -- but two of the three Python
modules had a hard crash bug that would surface on the very first real invocation (missing
`Enum` import; raw `date` objects passed to `json.dumps`), and a third bug silently defeated the
one feature (confidence badges) whose entire purpose is honest signaling per the spec. This
contradicts the prior build's finding that this model was the strongest performer (9/10 on
docstrings/types/signature-preserving edits) -- on this task it was writing new integration logic
across three files with real external dependencies (`json.dumps`, `Enum`), not mechanical
transforms on existing signatures, and that shows in the defect rate. Fast is not free here: this
run would not have functioned without a run-and-observe pass, not just a code read.

## qwen3.8:27b-mlx -- architecture plan

No corrections. `models.py` was taken verbatim from the plan's own dataclass definitions
(concrete field names, `Decimal`/`date` types throughout, no floats). The recurrence algorithm
pseudocode, the JSON schema, and the CLI design were all concrete and directly implementable --
every other model's prompt was built by copying sections of this plan almost unchanged. The one
design-level issue that caused real downstream trouble (item #1 above, the price-hike-killing
tolerance-gate ordering) originated in *this* plan's own step-4/step-6 ordering, not in ornith's
translation of it -- ornith implemented the pseudocode faithfully; the pseudocode itself had the
bug. Rating: **8/10** -- excellent as a concrete spec, docked one point because its most
consequential algorithmic choice (tolerance-before-plateau-detection) broke the spec's own
explicitly-named differentiating feature, and no self-check step caught it since architecture
plans aren't run.

---

## Summary table

| Model | Role | Wall time | Eval tok/s | Corrections needed | Rating |
|---|---|---:|---:|---:|---:|
| qwen3.8:27b-mlx | Architect | 822s (13.7 min) | 12.3 | 0 direct (1 design flaw cascaded downstream) | 8/10 |
| ornith:1.5-35b-a3b-gguf | recurrence.py + anomalies.py | 167s | 21.9 | 8 (1 spec-breaking) | 7/10 |
| ornith:1.5-35b-a3b-gguf | llm_client.py + normalize.py | 82s | 29.3 | 1 (real edge case) | 9/10 |
| muse-glimmer:30b-mlx | formats.py | 243s | 19.2 | 0 | (see combined 7/10) |
| muse-glimmer:30b-mlx | csv_parser.py | 435s | 15.0 | 1 | 7/10 |
| gemma4:e4b-mlx | report.py + render_json.py + render_html.py + README.md | 87s | 59.2 | 6 (2 crash bugs) | 5/10 |

Total local-model generation time: **~30 minutes** across 6 calls. Total corrections logged: **16**,
of which 3 were outright crash/silent-failure bugs (render_json's missing import, render_json's
unconverted dates, recurrence's price-hike-killing tolerance gate) that would not have been caught
without actually running the tool end-to-end against real data -- reading the generated code alone
would have looked plausible in every case.
