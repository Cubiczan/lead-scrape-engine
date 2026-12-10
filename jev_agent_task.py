"""Run one jev-ultrafast goal, print steps, token usage, est. cost, final URL and visible text (for adapters to parse)."""
import argparse, json, sys
from jev_ultrafast import Agent
PRICE_PER_M = 0.042  # USD per million input tokens (typesafe.ai/pricing, Dec 2026); output free
ap = argparse.ArgumentParser(); ap.add_argument("--url"); ap.add_argument("--goal"); ap.add_argument("--max-steps", type=int, default=12)
a = ap.parse_args()
tok = 0; state = None
with Agent(a.url, a.goal) as agent:
    for state in agent.run():
        for h in state.get("history", [])[-1:]:
            u = h.get("usage") or {}
            tok_h = u.get("input_tokens") or u.get("prompt_tokens") or 0
        tok = sum(((h.get("usage") or {}).get("input_tokens") or 0) for h in state.get("history", []))
        print(f"{state['elapsed_ms']:>6} ms  {len(state['history'])} actions  {state['status']}", flush=True)
        if len(state["history"]) >= a.max_steps: break
print(json.dumps({"final_url": state["page"]["url"] if state else None, "jev_input_tokens": tok,
                  "est_cost_usd": round(tok * PRICE_PER_M / 1e6, 6)}))
