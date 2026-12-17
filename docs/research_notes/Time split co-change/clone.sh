#!/bin/bash
# usage: clone.sh key url since
R=$(cd "$(dirname "$0")/../../.." && pwd)/workspaces/replay
k=$1; u=$2; s=$3
cd $R
if [ -n "$s" ]; then git clone --bare --filter=blob:none --shallow-since=$s -q $u $k > $R/$k.log 2>&1
else git clone --bare --no-local --no-hardlinks -q $u $k > $R/$k.log 2>&1; fi
echo done $k $? >> $R/$k.log
