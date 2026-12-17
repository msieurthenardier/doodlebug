#!/bin/sh
# usage: logs_run.sh <key> <owner/repo>
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
cd $S
uv run --no-project python -I $S/fetch_logs.py $S $1 $2 jobs/$1.pr.jsonl logs/$1.pr.jsonl
RF_MASS=100000 uv run --no-project python -I $S/fetch_logs.py $S $1 $2 jobs/$1.push.jsonl logs/$1.push.jsonl
