#!/bin/bash
# one-time: separate venv for vLLM (does not touch ~/thesis_pilot envs)
LOG=/mnt/d/Users/the author/Downloads/Temp/AItherd/courses/RTAI/p4-mve/r7/results/install_vllm.log
{
set -x
cd ~
if command -v uv >/dev/null; then uv venv -p 3.12 ~/r7_vllm && . ~/r7_vllm/bin/activate && uv pip install vllm bitsandbytes;
else python3 -m venv ~/r7_vllm && . ~/r7_vllm/bin/activate && pip install -U pip && pip install vllm bitsandbytes; fi
python -c "import vllm,torch;print('VLLM',vllm.__version__,'TORCH',torch.__version__,torch.cuda.is_available())"
echo INSTALL_DONE
} > $LOG 2>&1
