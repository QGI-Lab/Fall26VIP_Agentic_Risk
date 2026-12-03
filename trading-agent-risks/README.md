# trading-agent-risks

Experiment for the Fall26 VIP Agentic Risk pair case (question 3: backtest contamination / look-ahead). See `PLAN.md`.

## Setup
`TradingAgents/` is a git submodule (upstream TauricResearch, unmodified, pinned at v0.6.0).
It is registered in the top-level repo, so from the repo root after cloning:

    git submodule update --init trading-agent-risks/TradingAgents

Keep API keys and Alpaca paper keys in `.env` (gitignored).
