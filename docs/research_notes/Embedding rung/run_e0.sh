#!/bin/bash
cd /tmp/claude-1000/s/311121325945/scratchpad/embed
export HF_HUB_OFFLINE=1
for m in granite coderank qwen; do
  for r in the-one calcom grafana discourse nextjs rust; do
    [ -f out/emb_${r}_e0_${m}.pkl ] && continue
    kc=""; [ $m != coderank ] && kc="--keep-cache"
    .venv/bin/python stage3_embed.py $r $m e0_$m $kc 2>&1 | grep -v -i -E "warn|Loading|Token indices" >> logs/e0.log
  done
done
echo ALLDONE >> logs/e0.log
