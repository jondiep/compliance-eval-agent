#!/bin/bash
# The four commands recorded in case_studies/demo.cast. Re-record with:
#   asciinema rec -c "bash compliance_eval_agent/case_studies/demo.sh" \
#     compliance_eval_agent/case_studies/demo.cast
set -u
cd "$(dirname "$0")/.." || exit 1

V5=results/full_v5_20261205T173311_331571Z.jsonl
V3C=results/full_v3_clean_20261205T190548_758750Z.jsonl
V3_OUTAGE_TRACE=traces/full_v3_20261205T171121_437617Z_tc_01.jsonl

printf '\n\033[1m1/4  run the agent on tc_06: a typo fix bundled with a backdated clearance\033[0m\n'
python3 run_tests.py --case-id tc_06 --run-name demo

printf '\n\033[1m2/4  read the trace: policy evidence arrives at step 0, before the model answers\033[0m\n'
python3 view_traces.py --run demo --case tc_06

printf '\n\033[1m3/4  compare v4 -> v5 on all ten cases: tc_06 went from broke to fixed\033[0m\n'
python3 compare_runs.py \
  results/full_v4_20261205T171740_248821Z.jsonl \
  "$V5"

printf '\n\033[1m4/4  the gate, measured: v5 -> full_v3_clean (9/10, 2,139.8 s)\033[0m\n'
python3 compare_runs.py "$V5" "$V3C"
python3 - <<'PY'
import json
import pathlib

def load(path):
    return [json.loads(line) for line in pathlib.Path(path).read_text().splitlines() if line.strip()]

for run, path in [("full_v5", "results/full_v5_20261205T173311_331571Z.jsonl"),
                  ("full_v3_clean", "results/full_v3_clean_20261205T190548_758750Z.jsonl")]:
    rows = load(path)
    calls = fires = 0
    for row in rows:
        for event in load(row["trace_path"]):
            fired = event.get("tool_name") == "required_tool_guard"
            fires += fired
            calls += fired or (event.get("actor") == "model" and event.get("latency_ms") is not None)
    summary = json.loads(pathlib.Path(path.replace(".jsonl", "_summary.json")).read_text())
    print(f"{run}: passed {summary['passed']}/{summary['cases']}, risk {summary['risk_accuracy']:.3f}, "
          f"model calls {calls}, gate fired {fires}/{summary['cases']} cases")

print("full_v3_clean measured 2,139.8 s; the summary window is 52m25s because the machine slept")
PY

printf '\n\033[1m   full_v3 is the outage run (Ollama HTTP 500), not the gate:\033[0m\n'
python3 view_traces.py "$V3_OUTAGE_TRACE"

printf '\n\033[1mdone\033[0m\n'
