"""Live presentation demo script exercising every feature of Cost-Based LLM Router.

Prerequisites:
  1. docker compose up -d db
  2. uv run alembic upgrade head
  3. uv run uvicorn llm_router.main:app --reload
  4. (Optional) ollama serve && ollama pull nomic-embed-text (for semantic cache)

Run:
  uv run python scripts/demo_presentation.py
"""

import json
import sys

import httpx

BASE_URL = "http://127.0.0.1:8000"


def section(title: str) -> None:
    print(f"\n{'=' * 70}\n{title}\n{'=' * 70}")


def show(label: str, data: object) -> None:
    print(f"[{label}]")
    print(json.dumps(data, indent=2, default=str))


def main() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        # 1. Health & Readiness
        section("1. Health, Readiness & Model Registry")
        show("GET /health", client.get("/health").json())
        show("GET /ready", client.get("/ready").json())
        show("GET /models", client.get("/models").json())
        show("GET /providers", client.get("/providers").json())

        # 2. Rule-Based Routing Policies (cost_first vs quality_first vs balanced)
        section("2. Rule-Based Routing Policies")
        for policy in ("cost_first", "balanced", "quality_first"):
            res = client.post(
                "/chat",
                json={"prompt": f"Explain {policy} routing in one sentence.", "policy": policy},
            ).json()
            show(
                f"POST /chat (policy={policy})",
                {
                    "selected_model": res["routing"]["selected_model"],
                    "reason": res["routing"]["reason"],
                    "estimated_cost": res["estimated_cost"],
                    "recorded_cost": res["recorded_cost"],
                },
            )

        # 3. Exact-Match Response Caching
        section("3. Exact-Match Response Caching")
        exact_payload = {
            "prompt": "What is binary search?",
            "policy": "cost_first",
            "temperature": 0.2,
        }
        miss = client.post("/chat", json=exact_payload).json()
        hit = client.post("/chat", json=exact_payload).json()
        show(
            "1st call (cache miss)", {"cache_hit": miss["cache_hit"], "cost": miss["recorded_cost"]}
        )
        show(
            "2nd call (exact cache hit)",
            {
                "cache_hit": hit["cache_hit"],
                "cache_type": hit.get("cache_type"),
                "recorded_cost": hit["recorded_cost"],
                "avoided_cost": hit.get("avoided_cost"),
            },
        )

        # 4. Semantic Caching (if SEMANTIC_CACHE_ENABLED=true & Ollama running)
        section("4. Semantic Caching (Paraphrased Prompt)")
        paraphrase = client.post(
            "/chat",
            json={
                "prompt": "How does the binary search algorithm work?",
                "policy": "cost_first",
                "temperature": 0.2,
            },
        ).json()
        show(
            "Paraphrased prompt result",
            {
                "cache_hit": paraphrase["cache_hit"],
                "cache_type": paraphrase.get("cache_type"),
                "similarity_score": paraphrase.get("similarity_score"),
            },
        )

        # 5. Model Intelligence, Task Classification & Benchmark Profiling
        section("5. Model Intelligence & Benchmark Profiling")
        bench = client.post(
            "/models/mock-small/benchmark", json={"update_quality_tier": False}
        ).json()
        show("POST /models/mock-small/benchmark", bench)

        # 6. Adaptive UCB Routing & User Feedback
        section("6. Adaptive UCB Routing & Feedback")
        adaptive_res = client.post(
            "/chat",
            json={"prompt": "Write a Python function to reverse a list.", "policy": "adaptive"},
        ).json()
        show(
            "POST /chat (policy=adaptive)",
            {
                "selected_model": adaptive_res["routing"]["selected_model"],
                "task_classification": adaptive_res["routing"].get("task_classification"),
                "exploration_used": adaptive_res["routing"].get("exploration_used"),
                "adaptive_scores": adaptive_res["routing"].get("adaptive_scores"),
                "reason": adaptive_res["routing"]["reason"],
            },
        )
        fb = client.post(
            "/feedback",
            json={"request_id": adaptive_res["request_id"], "rating": 5, "thumbs_up": True},
        )
        show("POST /feedback", fb.json())

        # 7. Provider Failure & Automatic Fallback
        section("7. Provider Failure & Automatic Fallback")
        fallback_res = client.post(
            "/chat",
            json={
                "prompt": "Test automatic fallback",
                "policy": "cost_first",
                "simulate_failure": True,
                "simulate_failure_models": ["mock-small"],
            },
        ).json()
        show(
            "Fallback result",
            {
                "selected_model": fallback_res["routing"]["selected_model"],
                "fallback_used": fallback_res["routing"]["fallback_used"],
            },
        )

        # 8. Budget Management & Rejection (HTTP 429)
        section("8. Budget Management & Overspend Rejection")
        budget = client.put(
            "/budgets", json={"limit": 0.0001, "period": "daily", "enabled": True}
        ).json()
        show("PUT /budgets", budget)
        rejected = client.post(
            "/chat", json={"prompt": "Uncached expensive prompt", "model": "mock-large"}
        )
        show(f"Over-budget POST /chat (HTTP {rejected.status_code})", rejected.json())
        show("GET /budgets/usage", client.get("/budgets/usage").json())
        # Re-disable tight budget so subsequent demos aren't blocked
        client.put("/budgets", json={"limit": 10.0, "period": "monthly", "enabled": False})

        # 9. Analytics & Monitoring
        section("9. Analytics & Monitoring")
        show("GET /analytics/overview", client.get("/analytics/overview").json())
        show("GET /analytics/models", client.get("/analytics/models").json())
        show("GET /analytics/performance", client.get("/analytics/performance").json())
        show(
            "GET /analytics/recent-requests?limit=3",
            client.get("/analytics/recent-requests", params={"limit": 3}).json(),
        )


if __name__ == "__main__":
    try:
        main()
    except httpx.ConnectError:
        print(f"Error: Could not connect to {BASE_URL}. Start uvicorn first.", file=sys.stderr)
        sys.exit(1)
