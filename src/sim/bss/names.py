"""Synthetic customer-name generator. Per `01-bss_generator.md`.

No real entities. RFC 2606 reserved TLDs/numbers for emails/phones."""

from __future__ import annotations

import random
from typing import Final

ADJECTIVES: Final[tuple[str, ...]] = (
    "Bluestone", "Greenfield", "Ironpeak", "Quickwave", "Silverline",
    "Brightpath", "Northcrest", "Stormhaven", "Goldspire", "Cloudburst",
    "Embergate", "Tidewater", "Highmark", "Stonebrook", "Stillwater",
    "Foxglove", "Brightway", "Cinderfall", "Larkspur", "Meridian",
    "Polaris", "Trailhead", "Vanguard", "Westwind",
)

NOUNS: Final[tuple[str, ...]] = (
    "Logistics", "Holdings", "Industries", "Networks", "Systems",
    "Group", "Partners", "Solutions", "Services", "Technologies",
    "Communications", "Capital", "Dynamics", "Robotics", "Analytics",
    "Pharma", "Energy", "Foods", "Aerospace", "Maritime",
    "Automotive", "Retail", "Media", "Mining",
)

SUFFIXES_PER_REGION: Final[dict[str, tuple[str, ...]]] = {
    "EMEA": ("", "SA", "GmbH", "Ltd", "BV", "SpA"),
    "Americas": ("", "Inc", "LLC", "Corp"),
    "APAC": ("", "Pte Ltd", "K.K.", "Co Ltd", "Pty Ltd"),
}


def synth_customer_name(rng: random.Random, region: str) -> str:
    adj = rng.choice(ADJECTIVES)
    noun = rng.choice(NOUNS)
    suffix = rng.choice(SUFFIXES_PER_REGION.get(region, ("",)))
    return f"{adj} {noun}" + (f" {suffix}" if suffix else "")


__all__ = ["ADJECTIVES", "NOUNS", "SUFFIXES_PER_REGION", "synth_customer_name"]
