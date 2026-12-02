# Revision Assistant

A Python assistant that turns practice history and topic notes into revision plans.
DeepSeek interprets requests. SQLite queries and Python tools retrieve records,
read exercises and keep plans within a time budget.

## Features

- Rank topics by incorrect attempts and inspect recent wrong answers.
- Retrieve exercises with source references.
- Plan revision for the two highest-error topics or all topics with errors.
- Validate model output and retain readable execution traces.

## Run

Python 3.10 or later is required. The assistant uses the standard library.
Set DEEPSEEK_API_KEY in your environment, then run:

    python3 main.py --input "Plan 30 minutes of revision for my two topics with the most wrong answers."

Configuration is in config.json. The sample database contains 12 topics and
375 synthetic attempts. Each Markdown note contains an integer duration on the
first line and an exercise on the second line. The database is rebuilt from
data/schema.sql when the assistant starts.

## Checks

    python3 local_checks.py
    python3 assess.py
    python3 robustness.py

The last two commands call DeepSeek and require an API key. Runtime records are
written under results/. Classifier outputs are validated, but unfamiliar wording
can still be misinterpreted. Plans choose complete exercises in rank order and
may leave some time unused.

## MiniGPT experiment

The minigpt/ directory contains a separate character-level Transformer experiment.
Its benchmark can compare CPU and CUDA using matching initial weights and batches.

    python3 -m pip install -r minigpt/requirements.txt
    python3 minigpt/minigpt.py --devices cpu --repeats 1 --steps 200 --warmup 10 --out minigpt/reproduction

## Source attribution

The MiniGPT implementation and synthetic text dataset are adapted from
[LiuqianyuLarry/hi-agent-seminar](https://github.com/LiuqianyuLarry/hi-agent-seminar).
The revision assistant's simulated records and notes were generated for this project.
Development included AI assistance for implementation, testing and documentation.
