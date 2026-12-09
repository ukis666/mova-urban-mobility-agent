"""Micro-benchmark of an Ollama endpoint: cold load, prompt processing and generation speed.

Sends prompts of a fixed size (unique prefix each run, so no KV-cache reuse) and reports the
timings Ollama returns. Used to compare GPU backends and runtime settings (docs/DECISIONS.md).

Usage: python scripts/benchmark_backend.py --host http://127.0.0.1:11434 --model qwen3:4b-instruct
       [--num-ctx 8192] [--label vulkan_default] [--runs 3]
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
FILLER = ("Route option rt:home:university:bus_metro takes 31 minutes, costs 6.5 simulated credits, "
          "walks 420 metres and has one transfer at Central station. ")


def one(client: httpx.Client, model: str, num_ctx: int, prompt_words: int, gen_tokens: int) -> dict:
    text = f"[{uuid.uuid4()}] " + FILLER * (prompt_words // len(FILLER.split()) + 1)
    body = {"model": model, "stream": False, "think": False, "keep_alive": "10m",
            "messages": [{"role": "user", "content": text + "\nSummarise the options above in one long paragraph."}],
            "options": {"num_ctx": num_ctx, "num_predict": gen_tokens, "temperature": 0.2, "seed": 1}}
    t0 = time.perf_counter()
    r = client.post("/api/chat", json=body).json()
    wall = time.perf_counter() - t0
    pe_n, pe_s = r.get("prompt_eval_count", 0), r.get("prompt_eval_duration", 0) / 1e9
    ev_n, ev_s = r.get("eval_count", 0), r.get("eval_duration", 0) / 1e9
    return {"wall_s": round(wall, 2), "load_s": round(r.get("load_duration", 0) / 1e9, 2),
            "prompt_tokens": pe_n, "prompt_tok_s": round(pe_n / pe_s, 1) if pe_s else None,
            "gen_tokens": ev_n, "gen_tok_s": round(ev_n / ev_s, 1) if ev_s else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="http://127.0.0.1:11434")
    ap.add_argument("--model", default="qwen3:4b-instruct")
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--label", default="default")
    a = ap.parse_args()
    with httpx.Client(base_url=a.host, timeout=600) as c:
        c.post("/api/generate", json={"model": a.model, "keep_alive": 0})  # unload -> measure a cold start
        cold = one(c, a.model, a.num_ctx, 50, 8)
        warm_small = [one(c, a.model, a.num_ctx, 50, 32) for _ in range(a.runs)]
        warm_big = [one(c, a.model, a.num_ctx, 1500, 128) for _ in range(a.runs)]
        ps = c.get("/api/ps").json().get("models", [])
    med = lambda rows, k: statistics.median(x[k] for x in rows if x[k] is not None)
    out = {"label": a.label, "host": a.host, "model": a.model, "num_ctx": a.num_ctx,
           "cold_start": cold,
           "warm_small_prompt": {"median_wall_s": med(warm_small, "wall_s"), "runs": warm_small},
           "warm_large_prompt": {"median_wall_s": med(warm_big, "wall_s"),
                                 "median_prompt_tok_s": med(warm_big, "prompt_tok_s"),
                                 "median_gen_tok_s": med(warm_big, "gen_tok_s"), "runs": warm_big},
           "ollama_ps": [{k: m.get(k) for k in ("name", "size", "size_vram", "context_length")} for m in ps]}
    print(json.dumps(out, indent=1))
    d = ROOT / "docs" / "test_results" / "benchmarks"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"backend_{a.label}.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
