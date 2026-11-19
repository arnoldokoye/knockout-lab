"""Validation and shared evidence rules for knockout labels."""

import re

FIELDS = (
    "degree", "gpa_minimum", "graduation_window", "sponsorship",
    "citizenship_or_clearance", "term",
)
DEGREE_LEVELS = ("none", "associate", "bachelor", "master", "phd")
MONTH = re.compile(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])")


def normalize_whitespace(text):
    return " ".join(text.split())


def quote_is_valid(quote, text, *, title=""):
    if not isinstance(quote, str):
        return False
    quote = normalize_whitespace(quote)
    return bool(quote) and (
        quote in normalize_whitespace(text) or quote in normalize_whitespace(title)
    )


def empty_labels():
    return {
        field: {"status": "not_stated", "value": None, "strength": None, "quotes": []}
        for field in FIELDS
    }


def _object(value, keys):
    return isinstance(value, dict) and value.keys() == set(keys.split())


def _month(value):
    return value is None or isinstance(value, str) and MONTH.fullmatch(value) is not None


def _valid_value(field, value):
    if field == "degree":
        return (
            _object(value, "min_level kind fields")
            and value["min_level"] in DEGREE_LEVELS
            and value["kind"] in ("enrolled_in", "earned", "either")
            and isinstance(value["fields"], list)
            and all(isinstance(major, str) and major.strip() for major in value["fields"])
        )
    if field == "gpa_minimum":
        return type(value) in (int, float) and 0 <= value <= 4
    if field == "graduation_window":
        if not _object(value, "earliest latest"):
            return False
        earliest, latest = value["earliest"], value["latest"]
        return (
            _month(earliest) and _month(latest) and (earliest is not None or latest is not None)
            and (earliest is None or latest is None or earliest <= latest)
        )
    if field == "sponsorship":
        return value in ("not_available", "available")
    if field == "citizenship_or_clearance":
        return (
            _object(value, "us_citizen_required clearance other")
            and type(value["us_citizen_required"]) is bool
            and value["clearance"] in ("none", "required", "obtainable", None)
            and (value["other"] is None or isinstance(value["other"], str) and value["other"].strip())
        )
    return (
        _object(value, "season year start duration_weeks")
        and value["season"] in ("spring", "summer", "fall", "winter", "year_round", None)
        and (value["year"] is None or type(value["year"]) is int and 1 <= value["year"] <= 9999)
        and _month(value["start"])
        and (value["duration_weeks"] is None
             or type(value["duration_weeks"]) is int and value["duration_weeks"] > 0)
        and any(item is not None for item in value.values())
    )


def validate_labels(labels, text, *, title="", check_quote_substrings=True):
    """Raise ValueError on an invalid six-field label or evidence quote."""
    if not isinstance(labels, dict) or labels.keys() != set(FIELDS):
        raise ValueError("labels must contain exactly the six schema fields")
    for field in FIELDS:
        label = labels[field]
        if not _object(label, "status value strength quotes"):
            raise ValueError(f"{field}: expected status, value, strength, and quotes")
        status, value = label["status"], label["value"]
        strength, quotes = label["strength"], label["quotes"]
        if status not in ("stated", "not_stated", "unclear"):
            raise ValueError(f"{field}: invalid status")
        if strength not in ("required", "preferred", None):
            raise ValueError(f"{field}: invalid strength")
        if not isinstance(quotes, list) or not all(
            isinstance(quote, str) and normalize_whitespace(quote)
            and (not check_quote_substrings or quote_is_valid(quote, text, title=title))
            for quote in quotes
        ):
            raise ValueError(f"{field}: each quote must be a nonempty verbatim substring")
        if status == "stated":
            if not _valid_value(field, value):
                raise ValueError(f"{field}: invalid stated value")
            if not quotes:
                raise ValueError(f"{field}: stated labels need evidence")
        elif status == "unclear":
            if value is not None:
                raise ValueError(f"{field}: unclear labels need a null value")
        else:
            absent_value = value is None or field == "sponsorship" and value == "not_stated"
            if not absent_value or strength is not None or quotes:
                raise ValueError(f"{field}: not_stated labels need empty evidence and strength")
