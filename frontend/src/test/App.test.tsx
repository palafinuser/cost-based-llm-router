import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "@/App";

function mockFetchHandlers(overrides: Record<string, unknown> = {}) {
  const defaults: Record<string, unknown> = {
    "/health": { status: "ok" },
    "/models": [
      {
        model_identifier: "mock-small",
        provider: "mock",
        model_name: "mock-small",
        quality_tier: "medium",
        input_price_per_million: "100",
        output_price_per_million: "200",
        expected_latency_ms: 200,
        max_context_tokens: 10000,
        capabilities: ["chat"],
        task_scores: { coding: 0.65 },
        profile_source: "seed",
        last_evaluated_at: null,
        enabled: true,
      },
    ],
    "/providers": { providers: [{ name: "mock", available: true, models_available: null }] },
    "/analytics/overview": {
      total_requests: 12,
      successful_requests: 11,
      failed_requests: 1,
      rejected_requests: 0,
      cache_hits: 3,
      exact_cache_hits: 2,
      semantic_cache_hits: 1,
      cache_hit_rate: 25.0,
      total_tokens_processed: 420,
      total_recorded_cost: "0.0123",
      estimated_cache_savings: "0.0045",
      average_latency_ms: 42,
      fallback_count: 1,
      exploration_count: 2,
    },
    "/analytics/models": [
      {
        model_name: "mock-small",
        request_count: 12,
        token_usage: 420,
        total_recorded_cost: "0.0123",
        average_latency_ms: 42,
        failure_count: 1,
      },
    ],
    "/analytics/usage": [],
    "/analytics/recent-requests": { items: [], total: 0, limit: 5, offset: 0 },
    "/settings": {
      default_routing_policy: "balanced",
      default_model: "mock-small",
      cache_enabled: true,
      cache_ttl_seconds: 3600,
      semantic_cache_enabled: false,
      semantic_cache_similarity_threshold: 0.95,
      semantic_cache_ttl_seconds: 3600,
      ollama_embedding_model: "nomic-embed-text",
      task_classification_enabled: true,
      model_cache_ttl_seconds: 30,
    },
    "/providers/presets": [
      {
        provider_type: "openai",
        display_name: "OpenAI",
        default_base_url: "https://api.openai.com/v1",
        requires_api_key: true,
        supports_discovery: true,
        description: "OpenAI",
      },
    ],
    "/providers/configs": [],
    ...overrides,
  };

  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = typeof input === "string" ? input : input.toString();
    const path = new URL(url).pathname;

    if (path === "/chat" && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          request_id: "11111111-1111-1111-1111-111111111111",
          response: "Binary search divides the sorted array in half.",
          routing: {
            policy: "balanced",
            requested_model: "auto",
            selected_model: "mock-small",
            provider: "mock",
            reason: "Selected lowest balanced score.",
            fallback_used: false,
            expected_latency_ms: 200,
            candidates: ["mock-small"],
            excluded: {},
            task_classification: {
              task: "coding",
              complexity: "medium",
              reasoning_required: true,
              capabilities_required: ["chat"],
              minimum_quality: "medium",
              confidence: 0.8,
              fallback_used: false,
            },
          },
          usage: { input_tokens: 4, output_tokens: 10, total_tokens: 14 },
          estimated_cost: "0.0020",
          actual_cost: "0.0024",
          recorded_cost: "0.0024",
          avoided_cost: null,
          usage_source: "simulated",
          latency_ms: 15,
          cache_hit: false,
          cache_type: null,
          similarity_score: null,
          finish_reason: "stop",
          status: "completed",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }

    if (path === "/models/mock-small" && init?.method === "PATCH") {
      return new Response(
        JSON.stringify({
          ...(defaults["/models"] as Record<string, unknown>[])[0],
          enabled: false,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    }

    const payload = defaults[path];
    if (path === "/providers/configs" && init?.method === "POST") {
      return new Response(
        JSON.stringify({
          provider_id: "openai",
          provider_type: "openai",
          display_name: "OpenAI",
          base_url: "https://api.openai.com/v1",
          has_api_key: true,
          api_key_hint: "sk-••••9999",
          enabled: true,
          connection_status: "untested",
          last_error: null,
          last_connected_at: null,
          registered_model_count: 0,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      );
    }
    if (payload !== undefined) {
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    return new Response(JSON.stringify({ error: { message: "Not found" } }), { status: 404 });
  });
}

describe("Cost-Based LLM Router Frontend", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    sessionStorage.clear();
  });

  it("renders Overview metrics and navigates to Playground to submit a prompt", async () => {
    mockFetchHandlers();
    render(<App />);

    expect(await screen.findByText("12")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: /^Playground$/i }));
    const textarea = await screen.findByLabelText("Prompt");
    fireEvent.change(textarea, { target: { value: "Explain binary search" } });
    fireEvent.click(screen.getByRole("button", { name: /Run Request/i }));

    expect(
      await screen.findByText("Binary search divides the sorted array in half.")
    ).toBeInTheDocument();
    expect(screen.getByText("mock-small")).toBeInTheDocument();
  });

  it("validates blank prompts before calling /chat", async () => {
    const spy = mockFetchHandlers();
    window.history.pushState({}, "", "/playground");
    render(<App />);

    const submit = await screen.findByRole("button", { name: /Run Request/i });
    fireEvent.click(submit);

    expect(await screen.findByText("Prompt must not be blank.")).toBeInTheDocument();
    expect(spy).not.toHaveBeenCalledWith(
      expect.stringContaining("/chat"),
      expect.anything()
    );
  });

  it("persists model enable/disable toggle on Models page", async () => {
    const spy = mockFetchHandlers();
    window.history.pushState({}, "", "/models");
    render(<App />);

    const toggle = await screen.findByRole("switch", { name: "Toggle mock-small" });
    fireEvent.click(toggle);

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith(
        expect.stringContaining("/models/mock-small"),
        expect.objectContaining({ method: "PATCH" })
      );
    });
  });

  it("allows adding a cloud provider on Settings page", async () => {
    const spy = mockFetchHandlers();
    window.history.pushState({}, "", "/settings");
    render(<App />);

    const addBtn = await screen.findByRole("button", { name: /Add Provider/i });
    fireEvent.click(addBtn);

    const keyInput = await screen.findByPlaceholderText("sk-...");
    fireEvent.change(keyInput, { target: { value: "sk-test-9999" } });
    fireEvent.click(screen.getByRole("button", { name: /Save Provider/i }));

    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith(
        expect.stringContaining("/providers/configs"),
        expect.objectContaining({ method: "POST" })
      );
    });
  });

  it("renders fenced code blocks separately from prose in Playground", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const path = new URL(url).pathname;
      if (path === "/chat" && init?.method === "POST") {
        return new Response(
          JSON.stringify({
            request_id: "22222222-2222-2222-2222-222222222222",
            response: "Here is an example:\n\n```python\ndef add(a, b):\n    return a + b\n```\n\nUse it directly.",
            routing: {
              policy: "balanced",
              requested_model: "auto",
              selected_model: "mock-small",
              provider: "mock",
              reason: "Selected lowest balanced score.",
              fallback_used: false,
              expected_latency_ms: 200,
              candidates: ["mock-small"],
              excluded: {},
            },
            usage: { input_tokens: 4, output_tokens: 18, total_tokens: 22 },
            estimated_cost: "0.0020",
            actual_cost: "0.0024",
            recorded_cost: "0.0024",
            avoided_cost: null,
            usage_source: "simulated",
            latency_ms: 15,
            cache_hit: false,
            cache_type: null,
            similarity_score: null,
            finish_reason: "stop",
            status: "completed",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (path === "/health") {
        return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
      }
      if (path === "/models") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    window.history.pushState({}, "", "/playground");
    render(<App />);

    fireEvent.change(screen.getByLabelText("Prompt"), {
      target: { value: "Write python add" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Run Request/i }));

    expect(await screen.findByTestId("modular-code-block")).toBeInTheDocument();
    expect(screen.getAllByTestId("modular-text-block").length).toBe(2);
    expect(screen.getByRole("button", { name: "Copy python code" })).toBeInTheDocument();
  });

  it("switches dashboard color themes cleanly", async () => {
    mockFetchHandlers();
    window.history.pushState({}, "", "/");
    render(<App />);

    const select = await screen.findByLabelText("Color theme");
    fireEvent.change(select, { target: { value: "nord" } });

    expect(document.documentElement.getAttribute("data-theme")).toBe("nord");
    expect(document.documentElement.classList.contains("dark")).toBe(true);

    fireEvent.change(select, { target: { value: "indigo" } });
    expect(document.documentElement.getAttribute("data-theme")).toBe("indigo");
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });
});
