"""Deterministic boundary checks with scripted model outputs; no API calls."""
import json
import sqlite3
from pathlib import Path
from main import ROOT, run_workflow

CONFIG = json.loads((ROOT / "config.json").read_text())


def main():
    db = sqlite3.connect(":memory:")
    db.executescript((ROOT / "data/schema.sql").read_text())
    cases = [
        ("half_hour", "Plan half an hour of revision for my two topics with the most wrong answers.",
         {"intent": "plan", "minutes": 30, "scope": "top2"}, 30),
        ("zero_budget", "Plan 0 minutes of revision.",
         {"intent": "plan", "minutes": 0, "scope": "all"}, None),
        ("negative_budget", "Plan -5 minutes of revision.",
         {"intent": "plan", "minutes": 5, "scope": "all"}, None),
        ("unknown_topic", "Read my Quantum Mechanics notes.",
         {"intent": "note", "topic": "Quantum Mechanics"}, None),
        ("top2_boundary", "Plan 10 minutes for my two highest-error topics.",
         {"intent": "plan", "minutes": 10, "scope": "top2"}, 0),
        ("all_boundary", "Plan 10 minutes across all topics.",
         {"intent": "plan", "minutes": 10, "scope": "all"}, 9),
    ]
    rows = []
    for case_id, prompt, classified, expected in cases:
        events = []
        result = None
        error = None
        try:
            result = run_workflow(prompt, db, CONFIG, lambda _: json.dumps(classified),
                                  lambda event, **kw: events.append(dict(event=event, **kw)))
        except RuntimeError as failure:
            error = str(failure)
        passed = bool(error) if expected is None else (
            result is not None and result["values"]["total_minutes"] == expected
        )
        rows.append(dict(case_id=case_id, input=prompt, scripted_model_output=classified,
                         expected_minutes=expected, result=result, error=error,
                         passed=passed, trace=events))
        assert passed, case_id
    replies = iter(["invalid JSON", json.dumps({"intent": "rank"})])
    events = []
    result = run_workflow("Rank my topics.", db, CONFIG, lambda _: next(replies),
                          lambda event, **kw: events.append(dict(event=event, **kw)))
    passed = result["values"]["ranking"] == [("Matrix Operations", 5), ("Conditional Probability", 3)]
    assert passed
    rows.append(dict(case_id="invalid_json_recovery", passed=passed, trace=events, result=result))
    (ROOT / "results/local_robustness.json").write_text(
        json.dumps(dict(mode="scripted model outputs; no live API", cases=rows), indent=2)
    )
    print("Seven local robustness and recovery checks passed.")


if __name__ == "__main__":
    main()
