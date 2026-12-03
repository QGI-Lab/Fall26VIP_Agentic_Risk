#!/bin/bash
# ONE-TIME, on the Torch LOGIN node (needs internet). Builds the TradingAgents venv next to the vllm2 venv.
#   bash /scratch/$USER/trading-agent-risks/hpc/setup_torch.sh
set -euo pipefail
REPO=/scratch/$USER/trading-agent-risks
export PATH="$HOME/.local/bin:$PATH"
[ -d "$REPO/TradingAgents" ] || { echo "TradingAgents/ missing in $REPO - rsync the repo first"; exit 1; }
uv venv --managed-python --python 3.12 /scratch/$USER/envs/ta
source /scratch/$USER/envs/ta/bin/activate
uv pip install -e "$REPO/TradingAgents" python-dotenv
python -c "import tradingagents; print('tradingagents OK')"
