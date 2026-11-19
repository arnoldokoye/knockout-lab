from collections import Counter
from datetime import date
from pathlib import Path
import random
import sqlite3
from tempfile import TemporaryDirectory

from scripts.sample_gold import read_candidates, sample_stratified, split_candidates


def test_read_and_split_candidates():
    with TemporaryDirectory(dir=Path.cwd()) as directory:
        path = Path(directory) / "synthetic.db"
        core = "Requirements " + "study " * 400
        with sqlite3.connect(path) as db:
            db.execute(
                """CREATE TABLE jobs (
                    id INTEGER, title TEXT, company TEXT, location TEXT, job_url TEXT,
                    source TEXT, description TEXT, date_found TEXT, date_posted TEXT,
                    private_annotation TEXT
                )"""
            )
            db.execute("CREATE TABLE private_records (id INTEGER)")
            fixtures = [
                (1, "Design Internship", "Example Studio", core, "2026-09-30"),
                (2, "Design Intern", "example  studio", core.replace(" ", "\t") + "tail", "2026-10-10"),
                (3, "Engineering Co-op", "Other Studio", core.replace(" ", "\n"), "2026-10-09"),
                (4, "Staff Engineer", "Example Studio", core, "2026-10-08"),
                (5, "New Grad Engineer", "Example Studio", "Short text", "2026-11-19"),
                (6, "Entry-Level Engineer", "Example Studio", core, "invalid"),
            ]
            db.executemany(
                """INSERT INTO jobs (id, title, company, description, date_found)
                   VALUES (?, ?, ?, ?, ?)""",
                fixtures,
            )
        db.close()
        candidates, latest, stats = read_candidates(path)

    assert latest == date(2026, 11, 19)
    assert stats == {
        "db_rows_read": 6,
        "length_kept": 5,
        "title_filter_kept": 4,
        "missing_or_invalid_candidate_dates": 1,
    }
    pool = split_candidates(candidates, date(2026, 10, 9))
    assert [(row["id"], row["split"]) for row in pool] == [(1, "dev"), (3, "test")]
    assert pool[1]["text"].startswith("Requirements\nstudy\nstudy")
    assert not any(row["blind"] for row in pool)
    assert set(pool[0]) == {
        "id", "split", "blind", "title", "company", "location", "job_url",
        "source", "date_found", "text",
    }


def test_stratified_sample_reserves_capacity_for_both_splits():
    pool = [
        {
            "id": index,
            "split": split,
            "company": company,
            "date_found": month + "-01",
            "source": source,
        }
        for index, (split, company, month, source) in enumerate(
            [
                ("dev", "Example A", "2026-08", "main"),
                ("dev", "Example A", "2026-08", "main"),
                ("dev", "Example A", "2026-08", "main"),
                ("dev", "Example A", "2026-08", "main"),
                ("dev", "Example B", "2026-09", "secondary"),
                ("dev", "Example C", "2026-08", "main"),
                ("test", "Example A", "2026-11", "main"),
                ("test", "Example A", "2026-11", "main"),
            ]
        )
    ]
    quotas = {"dev": 3, "test": 2}
    result = sample_stratified(pool, quotas, random.Random(15))
    assert result == sample_stratified(pool, quotas, random.Random(15))
    assert Counter(row["split"] for row in result) == quotas
    assert Counter(row["company"] for row in result) == {
        "Example A": 3,
        "Example B": 1,
        "Example C": 1,
    }
    assert {row["source"] for row in result} == {"main", "secondary"}
