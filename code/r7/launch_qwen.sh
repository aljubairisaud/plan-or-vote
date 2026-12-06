#!/bin/bash
# usage: launch_qwen.sh <exp_id> <limit|all> ; runs in WSL with thesis venv_us, logs to r7/results/<exp>.log
cd /mnt/d/Users/the author/Downloads/Temp/AItherd/courses/RTAI/p4-mve/r7
PY=~/thesis_pilot/.venv_us/bin/python
LIM=""; [ "$2" != "all" ] && LIM="--limit $2"
exec $PY run_r7.py --backend qwen --family np_calendar --experiment-id $1 --subset ${3:-none} --arms A,B,C,D,V $LIM --workers 8 --qwen-batch 8 > results/$1.log 2>&1

