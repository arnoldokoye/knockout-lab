import json
from argparse import Namespace

from knockout.schema import FIELDS
from scripts.adjudicate import build_plan, prompt_for, recheck, targets

NS = {"status": "not_stated", "value": None, "strength": None, "quotes": []}


def entry(**modes):
    out = {}
    for field in FIELDS:
        mode, label = modes.get(field, ("confirmed", NS))
        out[field] = {"mode": mode, "agreed": None if mode == "review" else label,
                      "candidates": [NS, dict(NS, status="unclear")] if mode == "review" else None,
                      "sources": ["a", "b"]}
    return out


def test_recheck_rules():
    assert recheck("graduation_window", dict(NS, status="unclear"))
    assert not recheck("graduation_window", NS)
    gpa = {"status": "stated", "value": 3.0, "strength": None, "quotes": ["3.0"]}
    assert recheck("gpa_minimum", gpa)
    assert not recheck("gpa_minimum", dict(gpa, strength="required"))
    term = {"status": "stated", "value": {"season": None, "year": 2027, "start": "2027-01",
                                          "duration_weeks": None}, "strength": None, "quotes": ["x"]}
    assert recheck("term", term)
    cit = {"status": "stated", "value": {"us_citizen_required": False, "clearance": None,
                                         "other": "located in the U.S."}, "strength": None, "quotes": ["x"]}
    assert recheck("citizenship_or_clearance", cit)
    assert not recheck("citizenship_or_clearance",
                       {**cit, "value": {**cit["value"], "us_citizen_required": True}})


def test_targets_and_prompt_hide_sources():
    e = entry(degree=("review", None), graduation_window=("audit", dict(NS, status="unclear")))
    marks = targets(e)
    assert marks == {"degree": "CONTESTED", "graduation_window": "RECHECK"}
    text = prompt_for({"title": "T", "text": "body <b>"}, e, marks)
    assert "candidate_1" in text and '"a"' not in text and "<b>" not in text


def test_build_plan_samples_both_groups(tmp_path):
    postings = {f"p{i}": entry(degree=("review", None)) for i in range(4)}
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"meta": {"seed": 1}, "postings": postings}))
    adj = tmp_path / "adj.jsonl"
    stated = {"status": "unclear", "value": None, "strength": None, "quotes": []}
    adj.write_text("".join(json.dumps({"id": p, "labels": {f: stated if f == "degree" else NS
                                                          for f in FIELDS}}) + "\n" for p in postings))
    out = tmp_path / "new.json"
    build_plan(Namespace(plan=plan, adjudicated=adj, out=out, per_group=2, seed=5))
    new = json.loads(out.read_text())
    items = [i for e in new["postings"].values() for i in e.values()]
    audits = [i for i in items if i["mode"] == "audit"]
    assert sum(i["origin"] == "adjudicated" for i in audits) == 2
    assert sum(i["origin"] == "agreed" for i in audits) == 2
    assert all(i["agreed"] is not None for i in items)
    assert new["postings"]["p0"]["degree"]["agreed"] == stated
