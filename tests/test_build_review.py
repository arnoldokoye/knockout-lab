import json
import subprocess
import sys
from pathlib import Path

import pytest

from knockout.schema import FIELDS, empty_labels
from scripts import build_review


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def plan_inputs(tmp_path):
    pool_path = tmp_path / "pool.jsonl"
    a_path = tmp_path / "a.jsonl"
    b_glob = str(tmp_path / "batch*.jsonl")
    a_labels = empty_labels()
    a_labels["degree"] = {
        "status": "stated",
        "value": {"min_level": "bachelor", "kind": "either", "fields": ["Economics"]},
        "strength": "required",
        "quotes": ["Bachelor's degree in Economics"],
    }
    a_labels["gpa_minimum"] = {
        "status": "stated", "value": 3.0, "strength": "required", "quotes": ["GPA of 3.0"],
    }
    b_labels = empty_labels()
    b_labels["degree"] = {
        **a_labels["degree"],
        "value": {**a_labels["degree"]["value"], "fields": ["economics"]},
        "quotes": ["degree in Economics"],
    }
    b_labels["gpa_minimum"] = {**a_labels["gpa_minimum"], "strength": "preferred"}

    ids = list(range(8))
    write_jsonl(pool_path, [{"id": i, "blind": False} for i in ids] +
                [{"id": "blind", "blind": True}])
    write_jsonl(a_path, [{"id": i, "labels": a_labels} for i in ids])
    # Only B covers the blind posting. Its fields are irrelevant to this plan.
    write_jsonl(tmp_path / "batch02.jsonl", [{"id": i, "labels": b_labels} for i in ids[4:]] +
                [{"id": "blind", "labels": {}}])
    write_jsonl(tmp_path / "batch01.jsonl", [{"id": i, "labels": b_labels} for i in ids[:4]])
    return pool_path, a_path, b_glob, a_labels, b_labels


def test_review_plan_classifies_leniently_and_tracks_candidate_sources(plan_inputs):
    pool, a_path, b_glob, a, b = plan_inputs
    plan = build_review.build_plan(pool, a_path, b_glob, audit_rate=0, seed=42)
    assert set(plan["postings"]) == {str(i) for i in range(8)}
    assert plan["meta"] == {
        "seed": 42, "audit_rate": 0, "a_path": str(a_path), "b_glob": b_glob,
        "counts": {field: {"confirmed": 0 if field == "gpa_minimum" else 8,
                           "review": 8 if field == "gpa_minimum" else 0, "audit": 0}
                   for field in FIELDS},
        "blind_released": False,
    }
    orders = set()
    for fields in plan["postings"].values():
        assert fields["degree"] == {
            "mode": "confirmed", "agreed": a["degree"], "candidates": None,
            "sources": ["a", "b"],
        }
        review = fields["gpa_minimum"]
        assert review["mode"] == "review"
        assert review["agreed"] is None
        assert dict(zip(review["sources"], review["candidates"])) == {
            "a": a["gpa_minimum"], "b": b["gpa_minimum"],
        }
        orders.add(tuple(review["sources"]))
    assert orders == {("a", "b"), ("b", "a")}


def test_audit_samples_across_confirmed_fields_with_a_seed(plan_inputs):
    paths = plan_inputs[:3]
    baseline = build_review.build_plan(*paths, audit_rate=0, seed=42)
    plan = build_review.build_plan(*paths, audit_rate=0.15, seed=42)
    assert plan == build_review.build_plan(*paths, audit_rate=0.15, seed=42)
    other = build_review.build_plan(*paths, audit_rate=0.15, seed=43)

    def audits(review_plan):
        return {(posting, field) for posting, fields in review_plan["postings"].items()
                for field, entry in fields.items() if entry["mode"] == "audit"}

    sampled = audits(plan)
    assert len(sampled) == 6  # 15% of the 40 fields that originally agreed.
    assert sampled != audits(other)
    for posting, field in sampled:
        assert plan["postings"][posting][field] == {
            **baseline["postings"][posting][field], "mode": "audit",
        }
        assert baseline["postings"][posting][field]["mode"] == "confirmed"
    for field, counts in plan["meta"]["counts"].items():
        assert sum(counts.values()) == 8
        assert counts["audit"] == sum(name == field for _, name in sampled)


@pytest.mark.parametrize("source", ["a", "b"])
def test_review_plan_fails_if_non_blind_posting_lacks_a_source(plan_inputs, source):
    pool, a_path, b_glob, _, _ = plan_inputs
    path = a_path if source == "a" else pool.with_name("batch01.jsonl")
    write_jsonl(path, [])
    with pytest.raises(ValueError, match=f"posting 0 lacks labels from source {source}"):
        build_review.build_plan(pool, a_path, b_glob, audit_rate=0, seed=42)


@pytest.mark.parametrize("rate", [-0.1, 1.1, float("nan")])
def test_review_plan_rejects_invalid_audit_rates(plan_inputs, rate):
    with pytest.raises(ValueError, match="audit rate must be between 0 and 1"):
        build_review.build_plan(*plan_inputs[:3], audit_rate=rate, seed=42)


def test_cli_writes_plan_and_prints_field_counts(plan_inputs, tmp_path):
    pool, a_path, b_glob, _, _ = plan_inputs
    output = tmp_path / "review_plan.json"
    result = subprocess.run(
        [sys.executable, str(Path(build_review.__file__).resolve()), "--pool", str(pool),
         "--a", str(a_path), "--b-glob", b_glob, "--out", str(output),
         "--audit-rate", "1", "--seed", "42"],
        cwd=tmp_path, capture_output=True, text=True, check=True,
    )
    assert result.stdout.splitlines() == [
        f"{field} confirmed=0 review=8 audit=0" if field == "gpa_minimum"
        else f"{field} confirmed=0 review=0 audit=8" for field in FIELDS
    ]
    assert json.loads(output.read_text(encoding="utf-8")) == build_review.build_plan(
        pool, a_path, b_glob, audit_rate=1, seed=42,
    )
