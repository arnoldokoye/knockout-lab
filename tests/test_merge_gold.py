import json

from knockout.schema import empty_labels
from scripts.merge_gold import main


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def stated(value, quote, strength="required"):
    return {"status": "stated", "value": value, "strength": strength, "quotes": [quote]}


def confirmed_fields(**labels):
    return {
        field: {"mode": "confirmed", "agreed": label, "candidates": None, "sources": ["a", "b"]}
        for field, label in (empty_labels() | labels).items()
    }


def run_merge(tmp_path, pool, plan, labels):
    pool_path, plan_path, labels_path, gold_path = (
        tmp_path / filename for filename in ("pool.jsonl", "plan.json", "labels.jsonl", "gold.jsonl")
    )
    write_jsonl(pool_path, pool)
    plan_path.write_text(json.dumps({"postings": plan}), encoding="utf-8")
    if labels is not None:
        write_jsonl(labels_path, labels)
    main([
        "--pool", str(pool_path), "--plan", str(plan_path), "--labels", str(labels_path),
        "--out", str(gold_path),
    ])
    return {row["id"]: row for row in map(json.loads, gold_path.read_text().splitlines())}


def test_merge_prefers_latest_human_fields_with_confirmed_fallback(tmp_path, capsys):
    gpa = stated(3.0, "Minimum GPA of 3.0")
    revised_gpa = stated(3.5, "Minimum GPA of 3.5")
    sponsorship = stated("available", "Sponsorship is available", strength=None)
    plan = {
        "1": confirmed_fields(gpa_minimum=gpa, sponsorship=sponsorship),
        "2": confirmed_fields(gpa_minimum=gpa),
        "3": confirmed_fields(),
        "4": confirmed_fields(gpa_minimum=gpa),
        "5": confirmed_fields(gpa_minimum=gpa),
    }
    plan["4"]["degree"]["mode"] = "audit"
    plan["5"]["term"].update(mode="review", agreed=None)
    pool = [{"id": number, "blind": number in (3, 6)} for number in range(1, 7)]
    rows = run_merge(tmp_path, pool, plan, [
        {"id": 1, "labels": {"gpa_minimum": gpa}, "notes": "Earlier"},
        {"id": 1, "labels": {"gpa_minimum": revised_gpa}, "notes": "Later", "unusable": True},
        {"id": 5, "labels": {"gpa_minimum": revised_gpa}},
        {"id": 6, "labels": empty_labels(), "unusable": False},
        {"id": 99, "labels": empty_labels()},
    ])

    assert list(rows) == [1, 2, 6]
    assert rows[1]["labels"] == empty_labels() | {"gpa_minimum": revised_gpa, "sponsorship": sponsorship}
    assert rows[1]["unusable"] is True
    assert rows[1]["notes"] == "Later"
    assert rows[2]["labels"]["gpa_minimum"] == gpa
    assert rows[2]["mode"] == "prefilled"
    assert rows[2]["unusable"] is False
    assert rows[6]["mode"] == "blind"
    assert rows[6]["labels"] == empty_labels()
    output = capsys.readouterr().out
    assert "Wrote 3 postings. Incomplete postings: 3" in output
    assert "3: degree, gpa_minimum" in output
    assert "4: degree" in output
    assert "5: term" in output


def test_merge_reports_lenient_audit_agreement_and_shuffled_picks(tmp_path, capsys):
    gpa = stated(3.0, "Minimum GPA of 3.0")
    mismatch = stated(3.5, "Minimum GPA of 3.5")
    degree_value = {"min_level": "bachelor", "kind": "enrolled_in", "fields": ["Math", "Physics"]}
    degree = stated(degree_value, "Pursuing a bachelor's degree in Math or Physics")
    matching_degree = stated(degree_value | {"fields": ["physics", "math"]}, "Math or Physics")
    sponsorship = stated("available", "Sponsorship is available", strength=None)
    no_sponsorship = stated("not_available", "Sponsorship is unavailable", strength=None)
    plan = {str(posting_id): confirmed_fields() for posting_id in ("first", "second", "unusable")}
    for fields in plan.values():
        fields["degree"].update(mode="audit", agreed=degree)
        fields["gpa_minimum"].update(mode="audit", agreed=gpa)
        fields["sponsorship"].update(
            mode="review", agreed=None, candidates=[sponsorship, no_sponsorship], sources=["b", "a"],
        )
    pool = [{"id": posting_id, "blind": False} for posting_id in plan]
    rows = run_merge(tmp_path, pool, plan, [
        {"id": "first", "labels": {"degree": matching_degree, "gpa_minimum": mismatch,
                                    "sponsorship": sponsorship},
         "queue": "review", "field_choice": {"sponsorship": "option1", "term": "option2"}},
        {"id": "second", "labels": {"degree": degree, "gpa_minimum": gpa, "sponsorship": no_sponsorship},
         "queue": "review", "field_choice": {"sponsorship": "option2"}},
        {"id": "unusable", "labels": empty_labels(), "unusable": True,
         "queue": "review", "field_choice": {"sponsorship": "manual"}},
    ])

    assert rows["first"]["field_choice"]["sponsorship"] == "option1"
    assert rows["unusable"]["unusable"] is True
    output = capsys.readouterr().out
    assert "degree: 2/2 (100.0%)" in output
    assert "gpa_minimum: 1/2 (50.0%)" in output
    assert "term: 0/0 (n/a)" in output
    assert "overall: 3/4 (75.0%)" in output
    assert "option1: a=0 b=1" in output
    assert "option2: a=1 b=0" in output
    assert "total: a=1 b=1" in output


def test_merge_without_label_file_keeps_confirmed_postings(tmp_path, capsys):
    pool = [{"id": "confirmed", "blind": False}, {"id": "blind", "blind": True}]
    rows = run_merge(tmp_path, pool, {"confirmed": confirmed_fields()}, None)
    assert list(rows) == ["confirmed"]
    assert "Incomplete postings: 1" in capsys.readouterr().out
