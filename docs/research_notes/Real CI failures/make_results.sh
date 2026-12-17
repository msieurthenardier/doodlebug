#!/bin/sh
# Assemble results.md from hand-written parts and generated tables.
S=/tmp/claude-1000/s/311121325945/scratchpad/realfail
O=$(cd "$(dirname "$0")/../../.." && pwd)/eval/cases/real-ci
SC=${1:-$O/scored_emb}
OUT="$(cd "$(dirname "$0")/../../.." && pwd)/docs/research_notes/Real CI failures/results.md"
cd $S
uv run --no-project python -I -B aggregate.py $SC > tables.md
{
  cat head.md
  echo
  echo "## Data: what was collected and what the filters removed"
  echo
  python3 -I -B counts.py $O
  echo
  cat data_notes.md
  echo
  echo "## Pooled results"
  sed -n '/^### Pooled/,/^## Examples/p' tables.md | sed '$d' | sed 's/^### /### /'
  echo
  echo "## Per-repo results"
  sed -n '1,/^### Pooled/p' tables.md | sed '$d'
  echo
  echo "## Real failures vs the co-change proxy (test-level recall here, link-pair recall in the replay)"
  uv run --no-project python -I -B compare.py $S $SC
  echo
  cat compare_notes.md
  echo
  sed -n '/^## Examples/,$p' tables.md
  echo
  cat method_draft.md
  echo
  cat limits.md
} > "$OUT"
echo written "$OUT"
