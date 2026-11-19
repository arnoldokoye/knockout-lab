import json
import sys
from types import SimpleNamespace

import pytest

from knockout.baselines.regex_vetoes import load_extractor, predict
from knockout.schema import empty_labels
from scripts.evaluate import DEFAULT_PROFILE, evaluate, knockout, main, read_jsonl


def stated(value, *quotes, strength="required"):
    return {"status": "stated", "value": value, "strength": strength, "quotes": list(quotes)}


def labels_with_gpa(value, *quotes, strength="required"):
    labels = empty_labels()
    labels["gpa_minimum"] = stated(value, *quotes, strength=strength)
    return labels


def write_jsonl(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


@pytest.mark.parametrize("relative_rank", ["rank", "jobhunt/rank"])
def test_regex_adapter_imports_only_vetoes_and_preserves_coverage(tmp_path, relative_rank):
    rank = tmp_path / relative_rank
    rank.mkdir(parents=True)
    (rank / "__init__.py").write_text("raise AssertionError('must not import the package')\n")
    (rank / "vetoes.py").write_text(
        "def required_clauses(text):\n"
        "    return ((line, True) for line in text.splitlines())\n"
        "def degree_requirements(title, clauses):\n"
        "    yield 'program', {4}, title\n"
        "def gpa_floor(clauses):\n"
        "    yield 3.0, clauses[0][0]\n"
        "    yield 3.2, clauses[1][0]\n"
        "def graduation_window(clauses):\n"
        "    yield (2026, 12), (2027, 6), clauses[2][0]\n",
        encoding="utf-8",
    )
    old_path = sys.path.copy()
    old_bytecode = sys.dont_write_bytecode
    extractor = load_extractor(tmp_path)
    assert sys.path == old_path
    assert sys.dont_write_bytecode == old_bytecode
    assert not (rank / "__pycache__").exists()
    posting = {
        "id": 1,
        "title": "PhD Intern",
        "text": "Minimum GPA 3.0\nMinimum GPA 3.2\nGraduating between Dec 2026 and Jun 2027",
    }
    prediction = predict(posting, extractor)
    assert prediction["id"] == 1
    assert prediction["labels"]["degree"] == stated(
        {"min_level": "phd", "kind": "enrolled_in", "fields": []}, "PhD Intern",
    )
    assert prediction["labels"]["gpa_minimum"] == stated(3.2, "Minimum GPA 3.2")
    assert prediction["labels"]["graduation_window"]["value"] == {
        "earliest": "2026-12", "latest": "2027-06",
    }
    for field in ("sponsorship", "citizenship_or_clearance", "term"):
        assert not prediction["coverage"][field]
        assert prediction["labels"][field]["status"] == "not_stated"


def test_regex_adapter_marks_incompatible_constraints_unclear():
    earned = "Must hold a bachelor degree."
    enrolled = "Must be enrolled in a master program."
    deadline = "Must graduate by December 2026."
    earliest = "Must graduate after June 2027."
    text = " ".join((earned, enrolled, deadline, earliest))
    extractor = SimpleNamespace(
        required_clauses=lambda text: [],
        degree_requirements=lambda title, clauses: [
            ("earned", {2}, earned), ("program", {3}, enrolled),
        ],
        gpa_floor=lambda clauses: [],
        graduation_window=lambda clauses: [
            (None, (2026, 12), deadline), ((2027, 6), None, earliest),
        ],
    )
    labels = predict({"id": 1, "text": text}, extractor)["labels"]
    for field, quotes in {"degree": [earned, enrolled], "graduation_window": [deadline, earliest]}.items():
        assert labels[field] == {
            "status": "unclear", "value": None, "strength": None, "quotes": quotes,
        }


def test_evaluation_scores_cohorts_and_invalid_quotes(tmp_path):
    pred_path, gold_path, pool_path = (tmp_path / name for name in ("pred", "gold", "pool"))
    write_jsonl(
        pool_path,
        *(
            {"id": number, "text": "Minimum GPA 3.0", "split": split}
            for number, split in enumerate(("test", "test", "test", "dev", "test"), 1)
        ),
    )
    write_jsonl(
        gold_path,
        {"id": 1, "mode": "blind", "labels": empty_labels()},
        {"id": 1, "mode": "blind", "labels": labels_with_gpa(3.0, "Minimum GPA 3.0")},
        {"id": 2, "mode": "prefilled", "labels": labels_with_gpa(3.0, "Minimum GPA 3.0")},
        {"id": 3, "mode": "blind", "labels": empty_labels()},
        {"id": 4, "mode": "prefilled", "labels": empty_labels()},
        {"id": 5, "mode": "prefilled", "unusable": True},
    )
    write_jsonl(
        pred_path,
        {
            "id": 1,
            "coverage": {"term": False},
            "labels": labels_with_gpa(3.0, "Minimum   GPA 3.0", "invented", strength="preferred"),
        },
        {"id": 3, "labels": labels_with_gpa(2.5, "GPA")},
    )
    args = [
        "--pred", str(pred_path), "--gold", str(gold_path), "--pool", str(pool_path),
        "--split", "test", "--out-dir", str(tmp_path),
    ]
    main(args)
    json_path = tmp_path / "evaluation_test.json"
    report = json.loads(json_path.read_text())
    assert report["bootstrap_resamples"] == 1000
    assert report["excluded_unusable"] == report["missing_predictions"] == 1
    assert report["coverage"]["term"] is False
    groups = report["groups"]
    assert groups["blind"]["n"] == 2
    assert groups["prefilled"]["n"] == 1
    for metric, result in {
        "presence_precision": 0.5,
        "presence_recall": 0.5,
        "presence_f1": 0.5,
        "value_exact_match": 1.0,
        "strength_accuracy": 0.0,
        "quote_validity_rate": 2 / 3,
    }.items():
        assert groups["all"]["fields"]["gpa_minimum"][metric]["estimate"] == result
    assert groups["all"]["decision_accuracy"]["estimate"] == 1 / 3
    assert groups["blind"]["fields"]["gpa_minimum"]["presence_recall"]["estimate"] == 1
    assert groups["prefilled"]["fields"]["gpa_minimum"]["presence_precision"]["estimate"] is None
    assert groups["blind"]["decision_accuracy"]["ci95"] == [0, 1]
    assert "## Blind (2 postings)" in (tmp_path / "evaluation_test.md").read_text()
    assert report == evaluate(
        read_jsonl(pred_path), read_jsonl(gold_path), read_jsonl(pool_path),
        split="test", profile=DEFAULT_PROFILE,
    )


def test_knockout_requires_explicit_profile_conflict():
    labels = empty_labels()
    labels["degree"] = stated({"min_level": "master", "kind": "earned", "fields": []}, "Master")
    assert not knockout(labels, DEFAULT_PROFILE)
    assert knockout(labels, DEFAULT_PROFILE | {"highest_degree_earned": "bachelor"})
    labels = empty_labels()
    labels["sponsorship"] = stated("not_available", "No sponsorship")
    assert not knockout(labels, DEFAULT_PROFILE)
    assert knockout(labels, DEFAULT_PROFILE | {"needs_sponsorship": True})
