"""Look up airport codes by country, city, airport name, or IATA code."""

import json
import re
from collections import defaultdict
from functools import lru_cache
from pathlib import Path


_REFERENCE_PATH = Path(__file__).with_name("airport_reference.json")


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", value.casefold()).split())


def _contains_phrase(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


@lru_cache(maxsize=1)
def _location_indexes() -> tuple[dict[str, frozenset[str]], dict[str, frozenset[str]]]:
    with _REFERENCE_PATH.open(encoding="utf-8") as reference_file:
        reference = json.load(reference_file)

    airport_codes_by_country: dict[str, set[str]] = defaultdict(set)
    location_aliases: dict[str, set[str]] = defaultdict(set)

    for country in reference["countries"]:
        country_code = country["code"]
        for alias in country["aliases"]:
            normalized_alias = _normalize(alias)
            if normalized_alias:
                location_aliases[normalized_alias].add(country_code)

    for airport in reference["airports"]:
        airport_code = airport["iata"]
        country_code = airport["country"]
        if not re.fullmatch(r"[A-Z]{3}", airport_code):
            raise ValueError(f"Invalid IATA code in airport reference: {airport_code}")
        airport_codes_by_country[country_code].add(airport_code)
        location_aliases[airport_code.casefold()].add(airport_code)
        for value in (airport["name"], airport["municipality"]):
            normalized_alias = _normalize(value)
            if len(normalized_alias) >= 3:
                location_aliases[normalized_alias].add(airport_code)

    immutable_index = {
        alias: frozenset(codes)
        for alias, codes in location_aliases.items()
    }
    return (
        {
            country: frozenset(codes)
            for country, codes in airport_codes_by_country.items()
        },
        immutable_index,
    )


def resolve_location_codes(location: str) -> tuple[str, ...]:
    """Return all known airport codes matching a location phrase."""
    normalized_location = _normalize(location)
    if not normalized_location:
        return ()

    codes_by_country, location_aliases = _location_indexes()
    matched_codes: set[str] = set()
    for alias, codes in location_aliases.items():
        if _contains_phrase(normalized_location, alias):
            matched_codes.update(codes)
            for country_code in codes:
                matched_codes.update(codes_by_country.get(country_code, ()))

    return tuple(sorted(matched_codes))
