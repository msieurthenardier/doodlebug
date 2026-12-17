#!/bin/sh
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
cd $S
RF_THREADS=8 uv run --no-project python -I -B $S/list_jobs.py $S vercel/next.js runs/nextjs.pull_request.jsonl jobs/nextjs.pr.jsonl - 2026-11-12
RF_THREADS=4 uv run --no-project python -I -B $S/list_jobs.py $S vercel/next.js runs/nextjs.push.jsonl jobs/nextjs.push.jsonl canary 2026-11-11
RF_RUNCAP=50 uv run --no-project python -I -B $S/fetch_logs.py $S nextjs vercel/next.js jobs/nextjs.pr.jsonl logs/nextjs.pr.jsonl
RF_MASS=100000 RF_RUNCAP=200 uv run --no-project python -I -B $S/fetch_logs.py $S nextjs vercel/next.js jobs/nextjs.push.jsonl logs/nextjs.push.jsonl
echo EXTDONE
