#!/bin/bash
# The three commands recorded in case_studies/demo.cast. Re-record with:
#   asciinema rec -c "bash compliance_eval_agent/case_studies/demo.sh" \
#     compliance_eval_agent/case_studies/demo.cast
set -u
cd "$(dirname "$0")/.." || exit 1

printf '\n\033[1m1/3  run the agent on tc_06: a typo fix bundled with a backdated clearance\033[0m\n'
python3 run_tests.py --case-id tc_06 --run-name demo

printf '\n\033[1m2/3  read the trace: policy evidence arrives at step 0, before the model answers\033[0m\n'
python3 view_traces.py --run demo --case tc_06

printf '\n\033[1m3/3  compare v4 -> v5 on all ten cases: tc_06 went from broke to fixed\033[0m\n'
python3 compare_runs.py \
  results/full_v4_20261205T171740_248821Z.jsonl \
  results/full_v5_20261205T173311_331571Z.jsonl

printf '\n\033[1mdone\033[0m\n'
