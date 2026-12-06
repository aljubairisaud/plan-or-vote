@echo off
cd /d <project>
python -X utf8 r7/run_r7.py --backend vllm --family np_calendar --experiment-id r7_cal_m2v --subset r7/qwen_subset300.json --arms A,B,C,D,V --workers 48 > r7\results\r7_cal_m2v_sub.log 2>&1
python -X utf8 r7/run_r7.py --backend vllm --family np_calendar --experiment-id r7_cal_m2v --arms A,B,C,D,V --workers 48 > r7\results\r7_cal_m2v_full.log 2>&1
echo M2V_ALL_DONE >> r7\results\r7_cal_m2v_full.log
