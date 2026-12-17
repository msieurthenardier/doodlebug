#!/bin/sh
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
cd $S
while ! grep -q "done calls" jobs/nextjs.pr.log; do
  RF_RUNCAP=50 uv run --no-project python -I -B $S/fetch_logs.py $S nextjs vercel/next.js jobs/nextjs.pr.jsonl logs/nextjs.pr.jsonl
  sleep 30
done
RF_RUNCAP=50 uv run --no-project python -I -B $S/fetch_logs.py $S nextjs vercel/next.js jobs/nextjs.pr.jsonl logs/nextjs.pr.jsonl
while pgrep -f "list_jobs.py $S vercel/next.js runs/nextjs.push" > /dev/null; do sleep 30; done
RF_MASS=100000 RF_RUNCAP=200 uv run --no-project python -I -B $S/fetch_logs.py $S nextjs vercel/next.js jobs/nextjs.push.jsonl logs/nextjs.push.jsonl
echo ALLDONE
