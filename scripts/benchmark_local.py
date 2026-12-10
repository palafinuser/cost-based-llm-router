"""Lightweight local benchmark comparing mock models, Ollama models, and routing policies.

Note: MockProvider outputs are labeled usage_source='simulated' and do not represent real answer quality.
Ollama outputs are labeled usage_source='local' with $0 cloud API spend.
"""

import argparse
import csv
from pathlib import Path

import httpx

PROMPTS = [
    ("general_knowledge", "Explain how binary search works in two sentences."),
    (
        "summarization",
        "Summarize why database connection pooling improves throughput in one paragraph.",
    ),
    (
        "basic_reasoning",
        "If 3 workers take 6 hours to build a wall, how long do 6 workers take at the same rate?",
    ),
    ("code_generation", "Write a Python function is_palindrome(text: str) -> bool."),
    (
        "information_extraction",
        "Extract name and role as JSON from: 'Alice is the lead SRE at Acme.'",
    ),
]


def run_benchmark(base_url: str, output_csv: Path) -> None:
    base_url = base_url.rstrip("/")
    with httpx.Client(timeout=60.0) as client:
        models = client.get(f"{base_url}/models").json()
        ollama_models = [
            m["model_identifier"]
            for m in models
            if m.get("provider") == "ollama" and m.get("enabled", True)
        ]

        strategies: list[tuple[str, dict[str, object]]] = [
            ("mock-small", {"model": "mock-small", "policy": "balanced"}),
            ("mock-large", {"model": "mock-large", "policy": "balanced"}),
        ]
        for ollama_id in ollama_models[:2]:
            strategies.append((ollama_id, {"model": ollama_id, "policy": "balanced"}))
        strategies.extend(
            [
                ("auto:cost_first", {"model": "auto", "policy": "cost_first"}),
                ("auto:balanced", {"model": "auto", "policy": "balanced"}),
                ("auto:quality_first", {"model": "auto", "policy": "quality_first"}),
            ]
        )

        rows: list[dict[str, object]] = []
        for strategy_name, route_params in strategies:
            for category, prompt in PROMPTS:
                payload = {"prompt": prompt, "temperature": 0.2, "max_tokens": 128, **route_params}
                resp = client.post(f"{base_url}/chat", json=payload)
                if resp.status_code == 200:
                    data = resp.json()
                    usage = data["usage"]
                    routing = data["routing"]
                    rows.append(
                        {
                            "strategy": strategy_name,
                            "prompt_category": category,
                            "prompt": prompt,
                            "selected_model": routing["selected_model"],
                            "provider": routing["provider"],
                            "usage_source": data["usage_source"],
                            "input_tokens": usage["input_tokens"],
                            "output_tokens": usage["output_tokens"],
                            "latency_ms": data["latency_ms"],
                            "recorded_cost": data["recorded_cost"],
                            "cache_hit": data["cache_hit"],
                            "success": True,
                            "error": "",
                        }
                    )
                else:
                    rows.append(
                        {
                            "strategy": strategy_name,
                            "prompt_category": category,
                            "prompt": prompt,
                            "selected_model": "",
                            "provider": "",
                            "usage_source": "",
                            "input_tokens": 0,
                            "output_tokens": 0,
                            "latency_ms": 0,
                            "recorded_cost": "0",
                            "cache_hit": False,
                            "success": False,
                            "error": resp.text,
                        }
                    )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with output_csv.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} benchmark rows to {output_csv}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local router benchmark and export CSV.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--output", type=Path, default=Path("benchmark_results.csv"))
    args = parser.parse_args()
    run_benchmark(args.base_url, args.output)


if __name__ == "__main__":
    main()
