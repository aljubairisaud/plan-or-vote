#!/bin/bash
# Local vLLM server (127.0.0.1 only) for R7 M2. Same checkpoint as the HF backend.
export HF_HOME=/mnt/d/Cache/huggingface HF_HUB_OFFLINE=1
exec ~/r7_vllm085/bin/python -m vllm.entrypoints.openai.api_server --model /mnt/d/Cache/huggingface/hub/models--unsloth--Qwen2.5-7B-Instruct-bnb-4bit/snapshots/bdd404162d94997f390efbfa660eb3f21cbbc81d/ --served-model-name unsloth/Qwen2.5-7B-Instruct-bnb-4bit --host 127.0.0.1 --port 8000 \
  --quantization bitsandbytes --load-format bitsandbytes --max-model-len 10240 --gpu-memory-utilization 0.95 \
  --max-num-seqs 48 --max-num-batched-tokens 2048 --enable-prefix-caching --seed 0 \
  > /mnt/d/Users/the author/Downloads/Temp/AItherd/courses/RTAI/p4-mve/r7/results/vllm085_server.log 2>&1
