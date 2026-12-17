#!/bin/sh
H=$(cd "$(dirname "$0")" && pwd)
E=/tmp/claude-1000/s/311121325945/scratchpad/embed/out
O=$(cd "$(dirname "$0")/../../.." && pwd)/eval/cases/real-ci/scored_emb
W=$(cd "$(dirname "$0")/../../.." && pwd)/workspaces/replay
mkdir -p $H/out $H/scored_vdb $H/logs
PY="$H/.venv/bin/python -I"
# real-failure cases first (small), then replay repos small to large; one process at a time (onnxruntime uses all cores)
for k in grafana discourse nextjs; do
  $PY $H/vdb_real.py $k $W/$k $O/$k.scored.json $H/scored_vdb/$k.scored.json > $H/logs/real_$k.log 2>&1
done
for r in calcom grafana the-one discourse nextjs rust; do
  $PY $H/vdb_replay.py $r $E/s1_$r.pkl $W/$r $H/out/vdb_$r.pkl > $H/logs/$r.log 2>&1
done
for r in calcom grafana the-one discourse nextjs rust; do
  $PY $H/bench.py $E/s1_$r.pkl $r $H/out/bench_$r.json > $H/logs/bench_$r.log 2>&1
done
echo ALLDONE > $H/logs/all.done
