#!/bin/bash
# Local vLLM server (127.0.0.1 only) for R7 M2. Same checkpoint as the HF backend.
export HF_HOME=/mnt/d/Cache/huggingface HF_HUB_OFFLINE=1
. ~/r7_vllm/bin/activate
exec vllm serve unsloth/Qwen2.5-7B-Instruct-bnb-4bit --host 127.0.0.1 --port 8000 \
  --quantization bitsandbytes --max-model-len 10240 --gpu-memory-utilization 0.90 \
  --max-num-seqs 64 --enable-prefix-caching --seed 0 \
  > /mnt/d/Users/the author/Downloads/Temp/AItherd/courses/RTAI/p4-mve/r7/results/vllm_server.log 2>&1
