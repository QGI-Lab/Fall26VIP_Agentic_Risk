#!/bin/bash
# Fully unattended: start vLLM (Qwen3.5-9B) on this node, run the W1 (in-sample) + W3 (out-of-sample) backtests against it
# on the same node with all 4 analysts, write summaries, shut down. No tunnel, no interaction.
#   sbatch /scratch/$USER/trading-agent-risks/hpc/backtest_job.sbatch
# Override via env at submit time:  TICKERS=NVDA,AAPL EVERY=7 sbatch ...
#SBATCH --job-name=ta-backtest
#SBATCH --account=torch_pr_84_tandon_advanced
#SBATCH --partition=l40s_public,h200_public
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=48G
#SBATCH --time=06:00:00
#SBATCH --output=/scratch/%u/trading-agent-risks/runs/slurm-%x-%j.out
set -uo pipefail

REPO=/scratch/$USER/trading-agent-risks
MODEL="${MODEL:-Qwen/Qwen3.5-9B}"
TICKERS="${TICKERS:-NVDA,AAPL}"
EVERY="${EVERY:-7}"
ANALYSTS="${ANALYSTS:-market,social,news,fundamentals}"
PORT=8000

export HF_HOME=/scratch/$USER/hf_cache VLLM_CACHE_ROOT=/scratch/$USER/vllm_cache HF_HUB_OFFLINE=1
echo "node=$(hostname) model=$MODEL tickers=$TICKERS every=$EVERY analysts=$ANALYSTS"

# 1. Do compute nodes have internet? Backtests fetch prices/news/filings (yfinance, SEC, FRED).
if curl -s -m 15 -o /dev/null -w '%{http_code}' https://query1.finance.yahoo.com | grep -qE '^[1-5]'; then
  echo "internet: OK"
else
  echo "internet: NONE on compute node - data vendors unreachable. Aborting (use the Mac+tunnel route)."; exit 2
fi

# 1b. Preflight: every prerequisite is checked (and the venv built if missing) BEFORE the GPU is used.
export PATH="$HOME/.local/bin:$PATH"
fail() { echo "PREFLIGHT FAILED: $*"; exit 4; }
[ -f "$REPO/mvp/run_backtest.py" ] || fail "repo not synced to $REPO"
[ -d /scratch/$USER/hf_cache/hub/models--${MODEL//\//--} ] || fail "weights for $MODEL not in hf_cache"
[ -x /scratch/$USER/envs/vllm2/bin/vllm ] || fail "vllm2 venv missing"
if [ ! -x /scratch/$USER/envs/ta/bin/python ]; then
  echo "building ta venv (first run)"
  command -v uv >/dev/null || fail "uv not found"
  uv venv --managed-python --python 3.12 /scratch/$USER/envs/ta || fail "uv venv"
  uv pip install --python /scratch/$USER/envs/ta/bin/python -e "$REPO/TradingAgents" python-dotenv || fail "pip install"
fi
/scratch/$USER/envs/ta/bin/python -c "import tradingagents, dotenv" || fail "tradingagents/dotenv not importable"
echo "preflight: OK"

# 2. Start the model server in the background.
source /scratch/$USER/envs/vllm2/bin/activate
cd /scratch/$USER/vLLM
vllm serve "$MODEL" --host 127.0.0.1 --port $PORT --max-model-len 65536 \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder --served-model-name "$MODEL" \
  --default-chat-template-kwargs '{"enable_thinking": false}' > "$REPO/runs/vllm-$SLURM_JOB_ID.log" 2>&1 &
VLLM_PID=$!
trap 'kill $VLLM_PID 2>/dev/null' EXIT
deactivate

# 3. Wait up to 20 min for it to be ready.
for i in $(seq 240); do
  curl -s http://127.0.0.1:$PORT/v1/models >/dev/null && break
  kill -0 $VLLM_PID 2>/dev/null || { echo "vLLM died; see runs/vllm-$SLURM_JOB_ID.log"; exit 3; }
  sleep 5
done
curl -s http://127.0.0.1:$PORT/v1/models >/dev/null || { echo "vLLM not ready after 20 min"; exit 3; }
echo "vLLM ready"

# 4. Backtests (resumable: rerunning the job skips finished cells).
source /scratch/$USER/envs/ta/bin/activate
cd "$REPO/mvp"
export LLM_BASE_URL=http://127.0.0.1:$PORT/v1 LLM_MODEL="$MODEL"
for W in ${WINDOWS_LIST:-W1 W3}; do
  python run_backtest.py --window $W --tickers "$TICKERS" --every "$EVERY" --analysts "$ANALYSTS" \
    --run-id "${W}_qwen35-9b" 2>&1 | grep -v "Warning\|inplace\|pandas.pydata\|^  "
done
echo "=== COMPARE"
python run_backtest.py --compare ../runs/backtest/W1_qwen35-9b ../runs/backtest/W3_qwen35-9b | tee ../runs/compare_qwen35-9b.txt
echo done
