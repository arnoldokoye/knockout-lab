import pytest

from knockout.schema import empty_labels, validate_labels


def test_full_schema_and_normalized_evidence():
    text = (
        "Pursue statistics. GPA\t3.0. Graduate by June. No sponsorship. "
        "Secret clearance. Summer 2027."
    )
    values = {
        "degree": ({"min_level": "phd", "kind": "enrolled_in", "fields": ["statistics"]},
                   ["PhD Intern", "Pursue statistics"]),
        "gpa_minimum": (3.0, ["GPA 3.0"]),
        "graduation_window": ({"earliest": None, "latest": "2027-06"}, ["Graduate by June"]),
        "sponsorship": ("not_available", ["No sponsorship"]),
        "citizenship_or_clearance": (
            {"us_citizen_required": False, "clearance": "obtainable", "other": "Secret"},
            ["Secret clearance"],
        ),
        "term": (
            {"season": "summer", "year": 2027, "start": None, "duration_weeks": None},
            ["Summer 2027"],
        ),
    }
    labels = {
        field: {"status": "stated", "value": value, "strength": "required", "quotes": quotes}
        for field, (value, quotes) in values.items()
    }
    validate_labels(labels, text, title="PhD Intern")


@pytest.mark.parametrize(("field", "value"), [
    ("degree", {"min_level": "college", "kind": "earned", "fields": []}),
    ("degree", {"min_level": "bachelor", "kind": "either", "fields": "statistics"}),
    ("gpa_minimum", True),
    ("gpa_minimum", float("nan")),
    ("gpa_minimum", 4.1),
    ("graduation_window", {"earliest": "2027-13", "latest": None}),
    ("graduation_window", {"earliest": "2027-08", "latest": "2027-01"}),
    ("sponsorship", "unknown"),
    ("citizenship_or_clearance", {"us_citizen_required": 1, "clearance": None, "other": None}),
    ("term", {"season": "autumn", "year": None, "start": None, "duration_weeks": 4}),
    ("term", {"season": None, "year": None, "start": None, "duration_weeks": 0}),
])
def test_rejects_invalid_values(field, value):
    labels = empty_labels()
    labels[field].update(status="stated", value=value, strength="preferred", quotes=["Evidence"])
    with pytest.raises(ValueError, match=field):
        validate_labels(labels, "Evidence")


@pytest.mark.parametrize("quote", ["missing quote", "gpa 3.0", "  ", "Intern GPA", None])
def test_rejects_invalid_quote(quote):
    labels = empty_labels()
    labels["gpa_minimum"].update(status="stated", value=3, quotes=[quote])
    with pytest.raises(ValueError, match="substring"):
        validate_labels(labels, "GPA 3.0", title="Intern")


def test_unclear_preserves_strength_and_evidence():
    labels = empty_labels()
    labels["gpa_minimum"].update(status="unclear", strength="required", quotes=["8/10 GPA"])
    labels["sponsorship"]["value"] = "not_stated"
    validate_labels(labels, "8/10 GPA")
    labels["gpa_minimum"]["value"] = 3.2
    with pytest.raises(ValueError, match="null value"):
        validate_labels(labels, "8/10 GPA")
    del labels["term"]
    with pytest.raises(ValueError, match="exactly"):
        validate_labels(labels, "8/10 GPA")
