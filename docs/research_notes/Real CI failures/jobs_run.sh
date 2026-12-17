#!/bin/sh
# usage: jobs_run.sh <key> <owner/repo> <default_branch> [since]
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
cd $S
EV=pull_request; [ "$1" = calcom ] && EV=pull_request_target
uv run --no-project python -I $S/list_jobs.py $S $2 runs/$1.$EV.jsonl jobs/$1.pr.jsonl - $4
uv run --no-project python -I $S/list_jobs.py $S $2 runs/$1.push.jsonl jobs/$1.push.jsonl $3 $4
