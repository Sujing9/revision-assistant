"""Run the project requests using the key in the current terminal."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"


def main():
    if not os.environ.get("DEEPSEEK_API_KEY"):
        sys.exit("Set DEEPSEEK_API_KEY before running the evaluation.")
    requests = json.loads((ROOT / "tests/requests.json").read_text())
    with (RESULTS / "test_results_new.csv").open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["case_id", "actual_output", "checks", "success"])
        for case in requests:
            case_id = case["case_id"]
            run_id = f"{case_id}-manual-{os.getpid()}"
            result = subprocess.run(
                [sys.executable, "main.py", "--case-id", run_id, "--input", case["input"]],
                cwd=ROOT, capture_output=True, text=True,
            )
            path = RESULTS / f"{run_id}.json"
            path.write_text(result.stdout or json.dumps({"error": result.stderr}, ensure_ascii=False))
            writer.writerow([case_id, str(path.relative_to(ROOT)), case["success"],
                             "Pending review" if result.returncode == 0 else "Fail"])
            output.flush()
            print(case_id, "Recorded" if result.returncode == 0 else "Run failed", flush=True)


if __name__ == "__main__":
    main()
