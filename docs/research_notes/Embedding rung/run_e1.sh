#!/bin/bash
# fine-tune (E1) then rank with the fine-tuned model; the-one is skipped (no pre-window training pairs)
cd /tmp/claude-1000/s/311121325945/scratchpad/embed
export HF_HUB_OFFLINE=1 USE_HUB_KERNELS=NO
F="warn|Loading weights|Token indices|it/s\]|s/it\]|Computing widget|Writing model"
for m in ${MODELS:-granite qwen}; do
  for r in ${REPOS:-calcom grafana discourse nextjs rust}; do
    if [ ! -f out/train_${r}_${m}.json ] || [ -n "$RETRAIN" ]; then
      if [ $m = granite ]; then A="--epochs 4 --lr 3e-5 --mb 8 --bs 32 --qlen 1024"
      else A="--epochs 2 --lr 1e-4 --mb 8 --gc --bs 32 --qlen ${QLEN:-1024} --max-pairs ${MAXP:-1200}"; fi
      .venv/bin/python stage4_train.py $r $m $A 2>&1 | grep -v -i -E "$F" >> logs/train.log
    fi
    if [ $m = granite ]; then X="--path out/ft_${r}_granite"; else X="--adapter out/ft_${r}_qwen"; fi
    .venv/bin/python stage3_embed.py $r $m e1_$m $X 2>&1 | grep -v -i -E "$F" >> logs/e1.log
  done
done
echo ALLDONE >> logs/e1.log
