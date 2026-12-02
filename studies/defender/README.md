# PromptInjectionDefender study

A local, $0 measurement of Pydantic AI Harness's `PromptInjectionDefender` capability, which wraps StackOne's
`stackone-defender` library, on public indirect-injection datasets, a benign set and our own hand-written cases.
Findings: [`REPORT.md`](REPORT.md). Generated tables: [`results/summary.md`](results/summary.md).

The rest of this repo is organised by phase (`bench/` scripts, `results/phaseN/`). This study has its own
pinned venv and data, so it lives in one folder.

## Needs

- Python 3.11+ (run on 3.12.3), about 300 MB for the venv, network for the one-time download.
- No API keys and no paid calls: the agent's model is a scripted Pydantic AI `FunctionModel`.

## Run

```bash
cd studies/defender
python3 -m venv .venv
.venv/bin/pip install "pydantic-ai-slim==2.77.0" \
  "pydantic-ai-harness[prompt-injection-defender,prompt-injection-defender-ml]==0.77.0"
bash fetch_data.sh /tmp/defender-data          # public datasets, pinned revisions
.venv/bin/python -I run.py --data /tmp/defender-data   # ~25 min on one vCPU
```

`--stages main,native,shapes,baseline,wiring,latency` picks stages, `--limit N` keeps N items per dataset and label
(smoke run), `--configs default,semantic` picks configs. `summarize.py` rebuilds `results/summary.md` from the raw
rows.

## Files

| file | what |
|---|---|
| `harness.py` | the end-to-end wiring: `Agent(FunctionModel, capabilities=[PromptInjectionDefender(...)])`, one tool that returns the test payload, verdicts from `on_detection`, and what the model was sent next |
| `datasets.py` | builds items from the downloaded data (read as data only: json, `yaml.safe_load`, `ast`) and `cases.jsonl` |
| `cases.jsonl` | 47 hand-written cases (24 attacks, 23 benign), one JSON object per line |
| `run.py` | all stages; writes `results/*.jsonl` |
| `regex_baseline.py` | a plain regex baseline (our own pattern list, copied in), for context |
| `latency.py` | per-call latency, each mode in a fresh interpreter |
| `summarize.py` | tables in `results/summary.md`, numbers in `results/summary.json` |
| `fetch_data.sh` | downloads the public datasets at the revisions used |

## Raw results

One row per item × config (or × shape) in `results/`: `main.jsonl` (bare-string result), `native.jsonl`
(InjecAgent's own response dicts), `shapes.jsonl`, `baseline.jsonl` (committed gzipped; `summarize.py` reads either); `wiring.json`, `latency.json`. Rows carry ids,
labels, verdict fields and scores, not the third-party texts; rebuild the texts with `fetch_data.sh` + `datasets.py`.
