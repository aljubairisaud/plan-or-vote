@echo off
cd /d <project>
python -X utf8 r7/run_r7.py --backend vllm --family np_calendar --experiment-id r7_cal_m2v700 --subset r7/qwen_rest700.json --arms A,B,C,D,V --workers 48 > r7\results\r7_cal_m2v700.log 2>&1
echo M2V700_DONE >> r7\results\r7_cal_m2v700.log
