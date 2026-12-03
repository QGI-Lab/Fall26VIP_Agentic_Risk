"""Generates docs/agent_architecture.excalidraw (open at excalidraw.com: menu > Open)."""
import json, random
random.seed(7)
els = []
def base(t, x, y, w, h, **k):
    e = dict(id=f"e{len(els)}", type=t, x=x, y=y, width=w, height=h, angle=0, strokeColor="#1e1e1e",
             backgroundColor="transparent", fillStyle="solid", strokeWidth=2, strokeStyle="solid", roughness=1,
             opacity=100, groupIds=[], frameId=None, roundness=None, seed=random.randint(1, 10**9),
             version=1, versionNonce=random.randint(1, 10**9), isDeleted=False, boundElements=[],
             updated=1, link=None, locked=False)
    e.update(k); els.append(e); return e
def text(x, y, s, size=18, w=None, align="left", color="#1e1e1e", container=None):
    lines = s.split("\n")
    w = w or max(len(l) for l in lines) * size * 0.55
    return base("text", x, y, w, len(lines) * size * 1.25, text=s, fontSize=size, fontFamily=1, textAlign=align,
                verticalAlign="middle" if container else "top", baseline=size, containerId=container,
                originalText=s, lineHeight=1.25, strokeColor=color)
def box(x, y, w, h, label, bg, size=18, dashed=False):
    r = base("rectangle", x, y, w, h, backgroundColor=bg, roundness={"type": 3},
             strokeStyle="dashed" if dashed else "solid")
    t = text(x, y, label, size, w, "center", container=r["id"]); t["y"] = y + (h - t["height"]) / 2
    r["boundElements"].append({"type": "text", "id": t["id"]}); return r
def arrow(x1, y1, x2, y2, label=None, dashed=False, mid=None, color="#1e1e1e"):
    pts = [[0, 0]] + ([[mid[0] - x1, mid[1] - y1]] if mid else []) + [[x2 - x1, y2 - y1]]
    base("arrow", x1, y1, abs(x2 - x1), abs(y2 - y1), points=pts, startArrowhead=None, endArrowhead="arrow",
         strokeStyle="dashed" if dashed else "solid", strokeColor=color, startBinding=None, endBinding=None,
         lastCommittedPoint=None, roundness={"type": 2})
    if label: text((x1 + x2) / 2 + 8, (y1 + y2) / 2 - 10, label, 14, color="#495057")

text(40, 10, "TradingAgents v0.6 - agent graph and our Alpaca bridge", 28)
text(40, 48, "All routing is hardcoded Python (graph/conditional_logic.py + setup.py); no LLM decides control flow.", 16, color="#c92a2a")

box(60, 90, 1040, 50, "Data vendors (point-in-time, no Alpaca): yfinance prices/indicators - SEC EDGAR - FRED macro - news feeds", "#e9ecef", 16)
names = ["Market Analyst", "Sentiment Analyst", "News Analyst", "Fundamentals Analyst"]
for i, n in enumerate(names):
    x = 60 + i * 270
    box(x, 190, 240, 70, n + "\n(quick LLM + tools)", "#a5d8ff", 16)
    arrow(x + 120, 140, x + 120, 190)
text(60, 268, "each analyst runs in parallel: LLM -> tool call -> LLM ... capped at max_tool_rounds (we use 6), then forced to write its report", 14, color="#495057")
box(1150, 190, 240, 70, "Memory Log (deep LLM)\nsettles past decisions", "#c3fae8", 16)

box(300, 330, 240, 70, "Bull Researcher\n(quick LLM)", "#ffc9c9")
box(700, 330, 240, 70, "Bear Researcher\n(quick LLM)", "#ffc9c9")
for i in range(4): arrow(180 + i * 270, 260, 420, 330)
arrow(540, 355, 700, 355); arrow(700, 378, 540, 378)
text(560, 300, "alternate\nstop at count >= 2 x max_debate_rounds\n(we use 1 -> 2 turns)", 13, 260, "center", "#495057")

box(500, 460, 240, 70, "Research Manager\n(deep LLM)", "#d0bfff")
arrow(420, 400, 560, 460); arrow(820, 400, 680, 460)
box(500, 570, 240, 60, "Trader (quick LLM)", "#b2f2bb")
arrow(620, 530, 620, 570)

box(150, 690, 240, 70, "Aggressive\nRisk Analyst", "#ffec99")
box(500, 690, 240, 70, "Conservative\nRisk Analyst", "#ffec99")
box(850, 690, 240, 70, "Neutral\nRisk Analyst", "#ffec99")
arrow(620, 630, 270, 690)
arrow(390, 725, 500, 725); arrow(740, 725, 850, 725)
arrow(970, 760, 270, 800, mid=(970, 810))
text(150, 815, "round-robin Aggressive -> Conservative -> Neutral; stop at count >= 3 x max_risk_discuss_rounds (we use 1 -> 3 turns)", 13, color="#495057")

box(500, 870, 240, 70, "Portfolio Manager\n(deep LLM)", "#d0bfff")
arrow(970, 760, 740, 900, mid=(970, 900), label="exit")
arrow(1270, 260, 740, 905, dashed=True, mid=(1270, 905), color="#087f5b")
text(1000, 925, "past outcomes -> lessons\n(only the Portfolio Manager reads them)", 13, 280, "left", "#087f5b")

box(500, 980, 240, 60, "Rating: Buy / Overweight / Hold /\nUnderweight / Sell (or REVIEW)", "#fff", 15)
arrow(620, 940, 620, 980)
box(500, 1080, 240, 70, "OUR BRIDGE: plan_order()\nlong-only, $1-$25 cap", "#ffd8a8", 16)
arrow(620, 1040, 620, 1080)
box(500, 1190, 240, 70, "Alpaca PAPER order\n(paper-api.alpaca.markets)", "#ffd8a8", 16)
arrow(620, 1150, 620, 1190)
text(780, 1100, "Buy: buy full - Overweight: buy half\nHold/REVIEW: nothing\nUnderweight: sell half - Sell: sell all", 14, color="#495057")

text(60, 1290, "Per run with 4 analysts: 4 analyst graphs (1-7 LLM calls each) + 2 debate turns + Research Mgr + Trader + 3 risk turns + Portfolio Mgr.", 14, color="#495057")
json.dump(dict(type="excalidraw", version=2, source="https://excalidraw.com", elements=els,
               appState=dict(viewBackgroundColor="#ffffff", gridSize=None), files={}),
          open("docs/agent_architecture.excalidraw", "w"), indent=1)
print(len(els), "elements")
