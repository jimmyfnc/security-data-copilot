"""Retrieval eval: does the right control show up in the top-k results?

Usage:
    python evals/run_retrieval_eval.py            # k=5
    python evals/run_retrieval_eval.py --k 10 --min-hit-rate 0.8

Metrics
-------
hit@k  share of questions where an expected control is in the top k
MRR    mean reciprocal rank of the first expected control (1.0 = always first)

A retrieved enhancement counts for its parent: AC-2(3) is a hit for AC-2.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from copilot.config import get_settings
from copilot.embeddings import get_embedder
from copilot.rag.store import ControlStore

GOLDEN = Path(__file__).with_name("golden_retrieval.jsonl")


def is_match(retrieved: str, expected: str) -> bool:
    return retrieved == expected or retrieved.startswith(expected + "(")


def evaluate(store: ControlStore, k: int) -> tuple[float, float, list[dict]]:
    rows = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    results = []
    for row in rows:
        retrieved = [hit.control_id for hit in store.search(row["question"], k=k)]
        rank = next(
            (
                i
                for i, cid in enumerate(retrieved, start=1)
                if any(is_match(cid, exp) for exp in row["expected"])
            ),
            None,
        )
        results.append({**row, "retrieved": retrieved, "rank": rank})
    hit_rate = sum(r["rank"] is not None for r in results) / len(results)
    mrr = sum(1 / r["rank"] for r in results if r["rank"]) / len(results)
    return hit_rate, mrr, results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--min-hit-rate", type=float, default=0.0, help="Fail below this")
    args = parser.parse_args()

    settings = get_settings()
    store = ControlStore(settings.chroma_dir, get_embedder(settings))
    hit_rate, mrr, results = evaluate(store, args.k)

    for r in results:
        mark = f"rank {r['rank']}" if r["rank"] else "MISS  "
        print(f"{mark:7s} {'/'.join(r['expected']):7s} {r['question']}")
        if not r["rank"]:
            print(f"        got: {', '.join(r['retrieved'])}")
    print(f"\nembedder={settings.embed_provider}  hit@{args.k}={hit_rate:.2f}  MRR={mrr:.2f}")
    return 0 if hit_rate >= args.min_hit_rate else 1


if __name__ == "__main__":
    sys.exit(main())
