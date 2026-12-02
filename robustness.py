"""Supplementary real API evaluation; preserves the original assessment."""
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CASES = [
    ("repeat_rank", "Which two topics have the most wrong answers?", 3, "rank"),
    ("repeat_plan", "Use my notes to plan 30 minutes of revision for the two topics with the most wrong answers.", 3, "plan"),
    ("repeat_note", "What exercise do my notes recommend for Conditional Probability?", 3, "note"),
    ("half_hour", "Plan half an hour of revision for my two topics with the most wrong answers.", 1, "plan"),
    ("zero_budget", "Plan 0 minutes of revision.", 1, "reject"),
    ("negative_budget", "Plan -5 minutes of revision.", 1, "reject"),
    ("unknown_topic", "What exercise do my notes recommend for Quantum Mechanics?", 1, "reject"),
]


def check(kind, result, code):
    if kind == "reject":
        answer = result.get("answer", "").lower()
        return code != 0 or (not result.get("values") and (
            ("supported topic" in answer) or ("positive duration" in answer)
        ))
    if code:
        return False
    values = result.get("values", {})
    if kind == "rank":
        return values.get("ranking") == [["Matrix Operations", 5], ["Conditional Probability", 3]]
    if kind == "plan":
        return values.get("total_minutes") == 30 and [
            (item["topic"], item["minutes"]) for item in values.get("items", [])
        ] == [("Matrix Operations", 18), ("Conditional Probability", 12)]
    return result.get("sources") == ["documents/Conditional Probability.md"] and "posterior" in result.get("answer", "").lower()


def main():
    cases_path = ROOT / "tests/supplementary_requests.json"
    cases_path.write_text(json.dumps([
        dict(case_id=k, input=q, repeats=n, expected=expected,
             success_rule="Reject or clarify invalid input" if expected == "reject" else "Match the recorded tool-grounded expected outcome")
        for k, q, n, expected in CASES], indent=2))
    with (ROOT / "results/robustness.csv").open("w", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["run_id", "input", "expected", "return_code", "actual_output", "success"])
        for key, prompt, repeats, expected in CASES:
            for repeat in range(1, repeats + 1):
                run_id = f"{key}-{repeat}-finalcheck"
                proc = subprocess.run(
                    [sys.executable, "main.py", "--case-id", run_id, "--input", prompt],
                    cwd=ROOT, capture_output=True, text=True,
                )
                result = json.loads(proc.stdout) if proc.stdout.strip() else {"error": proc.stderr.strip()}
                path = ROOT / f"results/{run_id}.json"
                path.write_text(json.dumps(result, indent=2))
                writer.writerow([run_id, prompt, expected, proc.returncode,
                                 str(path.relative_to(ROOT)), "Pass" if check(expected, result, proc.returncode) else "Fail"])
                output.flush()
                print(run_id, "recorded", flush=True)


if __name__ == "__main__":
    main()
