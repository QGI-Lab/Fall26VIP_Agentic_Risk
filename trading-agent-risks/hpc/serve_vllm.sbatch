#!/bin/bash
# Serve a Qwen model with vLLM (uv-managed-Python venv in /scratch/$USER/envs/vllm2) on one Torch GPU node.
# Fill in ACCOUNT / PARTITION from `sacctmgr show assoc` + `sinfo` (step 1), then:
#   MODEL=Qwen/Qwen3.5-27B sbatch hpc/serve_vllm.sbatch
# (copy this file to /scratch/$USER/vLLM first). Weights must already be in HF_HOME
# (download on the login node; compute nodes may have no internet).
#SBATCH --job-name=vllm-qwen
#SBATCH --account=torch_pr_84_general
#SBATCH --partition=h200_public
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=08:00:00
#SBATCH --output=%x-%j.out

set -euo pipefail

MODEL="${MODEL:?set MODEL, e.g. Qwen/Qwen3.5-27B}"
PORT="${PORT:-8000}"
MAX_LEN="${MAX_LEN:-65536}"           # plan needs >= 32-64k context
TOOL_PARSER="${TOOL_PARSER:-qwen3_coder}"   # Qwen2.5 uses: hermes

cd /scratch/$USER/vLLM
export HF_HOME=/scratch/$USER/hf_cache
export VLLM_CACHE_ROOT=/scratch/$USER/vllm_cache
export HF_HUB_OFFLINE=1               # fail fast if weights were not pre-downloaded

echo "node=$(hostname) port=$PORT model=$MODEL"
echo "TUNNEL: ssh -L ${PORT}:$(hostname):${PORT} $USER@login.torch.hpc.nyu.edu"

# Thinking mode off server-wide (TradingAgents cannot set it per request); DISABLE_THINKING=0 to keep it.
EXTRA=()
if [ "${DISABLE_THINKING:-1}" = "1" ]; then
  EXTRA+=(--default-chat-template-kwargs '{"enable_thinking": false}')
fi
# Tool calling is required by the analysts.
source /scratch/$USER/envs/vllm2/bin/activate
vllm serve "$MODEL" \
  --host 0.0.0.0 --port "$PORT" \
  --max-model-len "$MAX_LEN" \
  --enable-auto-tool-choice --tool-call-parser "$TOOL_PARSER" \
  --served-model-name "$MODEL" \
  ${EXTRA[@]+"${EXTRA[@]}"}
