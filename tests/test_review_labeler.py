import json

import pytest

from knockout.schema import FIELDS, empty_labels
from labeler.__main__ import LabelStore
from test_labeler import request, save_payload, write_jsonl


def stated_gpa(value):
    return {"status": "stated", "value": value, "strength": "required", "quotes": ["Minimum GPA of 3.0."]}


@pytest.fixture
def review_store(tmp_path):
    pool = [
        {"id": i, "title": "Intern", "text": "Minimum GPA of 3.0.", "split": "test", "blind": i == 3}
        for i in range(1, 5)
    ]
    fields = {
        field: {"mode": "confirmed", "agreed": label, "candidates": None, "sources": ["a", "b"]}
        for field, label in empty_labels().items()
    }
    active = {
        **fields,
        "gpa_minimum": {"mode": "audit", "agreed": stated_gpa(3.0), "candidates": None, "sources": ["a", "b"]},
        "term": {
            "mode": "review", "agreed": None,
            "candidates": [
                empty_labels()["term"],
                {"status": "unclear", "value": None, "strength": None, "quotes": ["Intern"]},
            ],
            "sources": ["b", "a"],
        },
    }
    write_jsonl(tmp_path / "gold_pool.jsonl", pool)
    # A stale blind entry in a plan must never become eligible.
    postings = {"1": active, "2": fields, "3": active, "4": active}
    (tmp_path / "review_plan.json").write_text(json.dumps({"postings": postings}), encoding="utf-8")
    (tmp_path / "prelabels.jsonl").write_text("unused in the review queue", encoding="utf-8")
    return LabelStore(tmp_path, queue="review")


def test_review_queue_filters_and_redacts_plan(review_store):
    status, response = request(review_store, "GET", "/api/next?skip=%5B4%5D")
    assert status == 200
    assert response["posting"]["id"] == 1
    assert response["prelabel"] is None
    assert response["review"]["gpa_minimum"] == {"mode": "audit"}
    assert response["review"]["term"] == {
        "mode": "review", "candidates": review_store.review[1]["term"]["candidates"],
    }
    assert response["review"]["degree"] == {"mode": "confirmed", "agreed": empty_labels()["degree"]}
    assert response["progress"]["total"] == 2
    assert response["progress"]["fields_left"] == 4
    assert review_store.next_posting({1, 4})["posting"] is None
    assert review_store.next_posting({1, 4})["progress"]["fields_left"] == 4
    assert request(review_store, "POST", "/api/save", save_payload(3))[0] == 400


def test_review_save_persists_choices_and_server_modes(review_store):
    labels = empty_labels()
    labels["gpa_minimum"] = stated_gpa(3.0)
    labels["degree"] = {"status": "unclear", "value": None, "strength": None, "quotes": ["Intern"]}
    choices = dict.fromkeys(FIELDS, "confirmed") | {
        "gpa_minimum": "manual", "term": "option2", "degree": "edited",
    }
    status, response = request(
        review_store, "POST", "/api/save",
        save_payload(1, labels, field_choice=choices, field_modes={"term": "audit"}),
    )
    assert status == 200
    assert response["progress"]["fields_left"] == 2
    row = json.loads(review_store.path.read_text(encoding="utf-8"))
    assert row["labels"] == labels
    assert row["mode"] == "prefilled"
    assert row["prelabel_backend"] is None
    assert row["queue"] == "review"
    assert row["field_modes"] == dict.fromkeys(FIELDS, "confirmed") | {
        "gpa_minimum": "audit", "term": "review",
    }
    assert row["field_choice"] == choices
    restarted = LabelStore(review_store.path.parent, queue="review")
    assert restarted.next_posting(set())["posting"]["id"] == 4
    assert restarted.progress()["fields_left"] == 2


def test_review_save_validates_quotes_choices_and_confirmed_value(review_store):
    labels = empty_labels()
    choices = dict.fromkeys(FIELDS, "confirmed") | {"gpa_minimum": "manual", "term": "manual"}
    assert request(review_store, "POST", "/api/save", save_payload(1))[0] == 400
    bad_choice = choices | {"gpa_minimum": "option1"}
    assert request(review_store, "POST", "/api/save", save_payload(1, field_choice=bad_choice))[0] == 400

    labels["degree"]["status"] = "unclear"
    status, response = request(
        review_store, "POST", "/api/save", save_payload(1, labels, field_choice=choices),
    )
    assert status == 400 and "edit the confirmed label" in response["error"]

    labels = empty_labels()
    labels["gpa_minimum"] = dict(stated_gpa(3.0), quotes=["fabricated"])
    status, response = request(
        review_store, "POST", "/api/save", save_payload(1, labels, field_choice=choices),
    )
    assert status == 400 and "verbatim substring" in response["error"]
    assert not review_store.path.exists()


def test_released_plan_admits_blind_postings_and_sends_excerpt(tmp_path):
    import json
    from labeler.__main__ import LabelStore
    from knockout.schema import FIELDS, empty_labels
    text = ("About us. We build tools.\nQualifications\n"
            "Pursuing a bachelor's degree in computer science.\n"
            "Minimum GPA of 3.0 required for this summer 2027 internship.\n"
            "Candidates must be authorized to work in the U.S. without sponsorship.\n"
            + "Filler sentence here. " * 80)
    (tmp_path / "gold_pool.jsonl").write_text(json.dumps(
        {"id": "x", "title": "Intern", "text": text, "split": "test", "blind": True}) + "\n")
    label = empty_labels()["degree"]
    fields = {f: {"mode": "review", "agreed": None, "candidates": [label, label], "sources": ["a", "b"]}
              for f in FIELDS}
    plan = {"meta": {"blind_released": False}, "postings": {"x": fields}}
    (tmp_path / "review_plan.json").write_text(json.dumps(plan))
    assert LabelStore(tmp_path, queue="review").next_posting(set())["posting"] is None
    plan["meta"]["blind_released"] = True
    (tmp_path / "review_plan.json").write_text(json.dumps(plan))
    result = LabelStore(tmp_path, queue="review").next_posting(set())
    assert result["posting"]["id"] == "x"
    assert "bachelor" in result["excerpt"] and len(result["excerpt"]) < len(text)
    assert "sources" not in json.dumps(result["review"])
