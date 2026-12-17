#!/bin/sh
# Adds embedding ranks to eval/cases/real-ci/scored_emb/<key>.scored.json (in place, one tag after another).
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
E=/tmp/claude-1000/s/311121325945/scratchpad/embed
O=$(cd "$(dirname "$0")/../../.." && pwd)/eval/cases/real-ci/scored_emb
W=$(cd "$(dirname "$0")/../../.." && pwd)/workspaces/replay
PY="$E/.venv/bin/python -I -B"
for k in nextjs grafana discourse; do
  J=$O/$k.scored.json
  HF_HUB_OFFLINE=1 $PY $S/emb_score.py $E $k $W/$k $J $J qwen B EMB || exit 1
  HF_HUB_OFFLINE=1 $PY $S/emb_score.py $E $k $W/$k $J $J granite B EMBg || exit 1
  HF_HUB_OFFLINE=1 $PY $S/emb_score.py $E $k $W/$k $J $J granite B EMBg1 $E/out/ft_${k}_granite || exit 1
done
echo EMBDONE
