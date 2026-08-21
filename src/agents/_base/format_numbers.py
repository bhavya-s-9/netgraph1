"""Deterministic number-format cleanup for LLM Markdown output.

Small OSS models (gpt-oss-120b, gemma-4-31b-it, etc.) don't reliably obey
prompt rules like "round latency to 2 decimals" or "prices as integers
with no trailing .0" — even with explicit examples. The output then looks
sloppy: `24.013560925980258 ms`, `€48,000.0`, `95.00000001%`.

This post-processor is a safety net: regex-based, runs on the LLM's
Markdown BEFORE the numeric validator sees it, so both the operator's
view AND the validator get the tidy version.

Rules applied (in order — later rules see earlier fixes):
  1. Latency values: `123.4567 ms` → `123.46 ms`   (2 decimals)
  2. Bandwidth values: `10.0 Gbps` stays; `10.00 Gbps` → `10.0 Gbps`;
     `100.0000 Gbps` → `100.0 Gbps` (1 decimal, unless already integer)
  3. Prices: `€12345.0/mo` → `€12,345/mo`; `€48,000.0` → `€48,000`
  4. Percentages: `95.000%` → `95.0%` (1 decimal)

Non-goals: this DOES NOT invent numbers, round numbers into a different
value class (99.99 % availability stays 99.99), or touch link IDs / VRFs
/ dates / IP addresses. Every rule requires an explicit UNIT (`ms`,
`Gbps`, `%`, `€`) or currency prefix so link_ids like `L-00735--123.456`
are safe.

Numbers that appear WITHOUT a unit are left alone — the validator handles
"is this number traceable" separately.
"""

from __future__ import annotations

import re

# Matches: `123`, `123.4`, `123.4567` etc — optional decimal portion.
_NUM = r"(-?\d+(?:\.\d+)?)"


def _round_latency(match: re.Match[str]) -> str:
    num = float(match.group(1))
    return f"{num:.2f} {match.group(2)}"


def _round_bandwidth(match: re.Match[str]) -> str:
    num = float(match.group(1))
    # Integer-valued? Show as `100.0` not `100`, per prompt convention.
    if num == int(num):
        return f"{int(num)}.0 {match.group(2)}"
    return f"{num:.1f} {match.group(2)}"


def _fmt_price_integer(match: re.Match[str]) -> str:
    """`€12345.0/mo`, `€ 48,000.00`, etc → `€12,345/mo` / `€48,000`.
    Always strips any space between the currency and the number so output
    is consistent regardless of what the LLM emitted."""
    body = match.group(2)       # `12345.0` or `48,000.00`
    body_clean = body.replace(",", "")
    try:
        val = float(body_clean)
    except ValueError:
        return match.group(0)   # leave weird cases alone
    if val != int(val):
        # Non-integer price — keep 2 decimals (rare for MRC, common for FX)
        return f"€{val:,.2f}"
    return f"€{int(val):,}"


def _round_percent(match: re.Match[str]) -> str:
    num = float(match.group(1))
    # Availability targets like 99.99 have real precision — preserve 2 dp
    # when the number is >= 99 (SLA-availability heuristic).
    if num >= 99:
        return f"{num:.2f}%"
    return f"{num:.1f}%"


# Compile-once patterns.
# Latency: number followed by `ms` (allow non-breaking spaces + backticks).
_LATENCY_RE = re.compile(rf"{_NUM}\s*(ms|milliseconds?)\b", flags=re.IGNORECASE)
# Bandwidth: number followed by `Gbps` / `Mbps` / `G` (bare G is common:
# "40G", "100.0G" — only when preceded by a space/word boundary to avoid
# matching the middle of link IDs like `HundredGigE0/0/0`).
_BW_RE = re.compile(rf"(?<![A-Za-z]){_NUM}\s*(Gbps|Mbps|G|M)\b", flags=re.IGNORECASE)
# Prices: `€` (optionally with space) then number (optionally with thousands
# separators + decimals). Matches `€48,000.0`, `€ 48000`, `€48,000.00/mo`.
# Currency prefix captured so we can reinstate it.
_PRICE_RE = re.compile(r"(€\s?)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)")
# Percentages: number followed by `%`.
_PERCENT_RE = re.compile(rf"{_NUM}\s*%")


def format_numbers_in_markdown(md: str) -> str:
    """Apply all format rules to the LLM's Markdown. Returns the cleaned string.
    Idempotent — running twice gives the same result as running once."""
    if not md:
        return md
    md = _LATENCY_RE.sub(_round_latency, md)
    md = _BW_RE.sub(_round_bandwidth, md)
    md = _PRICE_RE.sub(_fmt_price_integer, md)
    md = _PERCENT_RE.sub(_round_percent, md)
    return md


__all__ = ["format_numbers_in_markdown"]
