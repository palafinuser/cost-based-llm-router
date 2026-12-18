import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ChevronDown, ChevronRight, Copy, Eraser, Send, ThumbsDown, ThumbsUp } from "lucide-react";
import { routerApi } from "@/services/api";
import type { ChatResponse, QualityRequirement, RoutingPolicy } from "@/types/api";
import { formatCurrency, formatLatency, formatTokens } from "@/lib/utils";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/Card";
import { ModularResponse } from "@/components/ModularResponse";
import { useToast } from "@/components/ui/Toast";
import { InfoTooltip } from "@/components/ui/Tooltip";

export function PlaygroundPage() {
  const { toast } = useToast();
  const queryClient = useQueryClient();

  const [prompt, setPrompt] = useState(() => sessionStorage.getItem("pg_prompt") || "");
  const [model, setModel] = useState(() => sessionStorage.getItem("pg_model") || "auto");
  const [modelSearch, setModelSearch] = useState("");
  const [policy, setPolicy] = useState<RoutingPolicy>(
    () => (sessionStorage.getItem("pg_policy") as RoutingPolicy) || "balanced"
  );
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [qualityReq, setQualityReq] = useState<QualityRequirement>("standard");
  const [maxCost, setMaxCost] = useState("");
  const [maxLatency, setMaxLatency] = useState("");
  const [temperature, setTemperature] = useState("0.2");
  const [maxTokens, setMaxTokens] = useState("256");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<ChatResponse | null>(null);
  const [showExplain, setShowExplain] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState(false);
  const [copiedResponse, setCopiedResponse] = useState(false);
  const [rawView, setRawView] = useState(false);
  const [feedbackSent, setFeedbackSent] = useState(false);

  useEffect(() => {
    sessionStorage.setItem("pg_prompt", prompt);
    sessionStorage.setItem("pg_model", model);
    sessionStorage.setItem("pg_policy", policy);
  }, [prompt, model, policy]);

  const modelsQuery = useQuery({
    queryKey: ["models"],
    queryFn: routerApi.listModels,
  });

  const chatMutation = useMutation({
    mutationFn: routerApi.chat,
    onSuccess: (data) => {
      setLastResult(data);
      setFeedbackSent(false);
      queryClient.invalidateQueries({ queryKey: ["analytics"] });
      queryClient.invalidateQueries({ queryKey: ["budgets"] });
    },
    onError: (err: Error) => {
      toast(err.message, "error");
    },
  });

  const feedbackMutation = useMutation({
    mutationFn: routerApi.submitFeedback,
    onSuccess: () => {
      setFeedbackSent(true);
      toast("Feedback recorded", "success");
    },
    onError: (err: Error) => {
      toast(err.message, "error");
    },
  });

  const enabledModels = (modelsQuery.data || []).filter((m) => m.enabled);
  const filteredModels = enabledModels.filter(
    (m) =>
      m.model_identifier.toLowerCase().includes(modelSearch.toLowerCase()) ||
      m.provider.toLowerCase().includes(modelSearch.toLowerCase())
  );

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (chatMutation.isPending) return;

    const trimmed = prompt.trim();
    if (!trimmed) {
      setValidationError("Prompt must not be blank.");
      return;
    }
    const parsedTemp = temperature !== "" ? Number(temperature) : undefined;
    if (parsedTemp !== undefined && (Number.isNaN(parsedTemp) || parsedTemp < 0 || parsedTemp > 2)) {
      setValidationError("Temperature must be between 0 and 2.");
      return;
    }
    const parsedMaxCost = maxCost !== "" ? Number(maxCost) : undefined;
    if (parsedMaxCost !== undefined && (Number.isNaN(parsedMaxCost) || parsedMaxCost < 0)) {
      setValidationError("Maximum cost must be 0 or greater.");
      return;
    }
    const parsedMaxLatency = maxLatency !== "" ? Number(maxLatency) : undefined;
    if (
      parsedMaxLatency !== undefined &&
      (Number.isNaN(parsedMaxLatency) || parsedMaxLatency <= 0)
    ) {
      setValidationError("Maximum latency must be greater than 0 ms.");
      return;
    }
    const parsedMaxTokens = maxTokens !== "" ? Number(maxTokens) : undefined;
    if (parsedMaxTokens !== undefined && (Number.isNaN(parsedMaxTokens) || parsedMaxTokens <= 0)) {
      setValidationError("Maximum output tokens must be greater than 0.");
      return;
    }

    setValidationError(null);
    chatMutation.mutate({
      prompt: trimmed,
      model,
      policy,
      quality_requirement: qualityReq,
      max_cost: parsedMaxCost,
      max_latency_ms: parsedMaxLatency ? Math.round(parsedMaxLatency) : undefined,
      temperature: parsedTemp,
      max_tokens: parsedMaxTokens ? Math.round(parsedMaxTokens) : undefined,
    });
  };

  const handleCopy = async (text: string, which: "prompt" | "response") => {
    await navigator.clipboard.writeText(text);
    if (which === "prompt") {
      setCopiedPrompt(true);
      setTimeout(() => setCopiedPrompt(false), 1500);
    } else {
      setCopiedResponse(true);
      setTimeout(() => setCopiedResponse(false), 1500);
    }
  };

  const handleClear = () => {
    setPrompt("");
    setLastResult(null);
    setValidationError(null);
    sessionStorage.removeItem("pg_prompt");
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Playground</h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Test prompts against the router and inspect model selection, cost, and latency.
        </p>
      </div>

      <Card>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label htmlFor="pg-prompt" className="text-xs font-medium text-[var(--text-secondary)]">
                  Prompt
                </label>
                {prompt && (
                  <button
                    type="button"
                    onClick={() => handleCopy(prompt, "prompt")}
                    className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
                  >
                    {copiedPrompt ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
                    {copiedPrompt ? "Copied" : "Copy prompt"}
                  </button>
                )}
              </div>
              <textarea
                id="pg-prompt"
                rows={4}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Ask a question, write code, or summarize text..."
                className="w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-muted)] focus:border-[#0070F3] focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="pg-policy"
                  className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-[var(--text-secondary)]"
                >
                  Routing Policy
                  <InfoTooltip text="Cost First picks cheapest; Balanced weighs cost & latency; Quality First picks highest tier; Adaptive uses UCB learning." />
                </label>
                <select
                  id="pg-policy"
                  value={policy}
                  onChange={(e) => setPolicy(e.target.value as RoutingPolicy)}
                  className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm focus:border-[#0070F3] focus:outline-none"
                >
                  <option value="balanced">Balanced</option>
                  <option value="cost_first">Cost First</option>
                  <option value="quality_first">Quality First</option>
                  <option value="adaptive">Adaptive (UCB)</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="pg-model"
                  className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]"
                >
                  Model Selection
                </label>
                <div className="space-y-1.5">
                  <input
                    type="text"
                    value={modelSearch}
                    onChange={(e) => setModelSearch(e.target.value)}
                    placeholder="Filter models..."
                    aria-label="Filter models"
                    className="h-7 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                  />
                  <select
                    id="pg-model"
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                    className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-3 text-sm focus:border-[#0070F3] focus:outline-none"
                  >
                    <option value="auto">Automatic (Router selects)</option>
                    {filteredModels.map((m) => (
                      <option key={m.model_identifier} value={m.model_identifier}>
                        {m.model_identifier} ({m.provider})
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            </div>

            {/* Collapsible Advanced Settings */}
            <div className="border-t border-[var(--border-color)] pt-3">
              <button
                type="button"
                onClick={() => setShowAdvanced((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                {showAdvanced ? (
                  <ChevronDown className="h-3.5 w-3.5" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5" />
                )}
                Advanced settings
              </button>

              {showAdvanced && (
                <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                      Quality Requirement
                    </label>
                    <select
                      value={qualityReq}
                      onChange={(e) => setQualityReq(e.target.value as QualityRequirement)}
                      className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-card)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                    >
                      <option value="basic">Basic</option>
                      <option value="standard">Standard</option>
                      <option value="high">High</option>
                    </select>
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                      Max Cost ($)
                    </label>
                    <input
                      type="number"
                      step="0.0001"
                      min="0"
                      value={maxCost}
                      onChange={(e) => setMaxCost(e.target.value)}
                      placeholder="No limit"
                      className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                      Max Latency (ms)
                    </label>
                    <input
                      type="number"
                      step="50"
                      min="1"
                      value={maxLatency}
                      onChange={(e) => setMaxLatency(e.target.value)}
                      placeholder="No limit"
                      className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                      Temperature
                    </label>
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      max="2"
                      value={temperature}
                      onChange={(e) => setTemperature(e.target.value)}
                      className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block text-xs text-[var(--text-secondary)]">
                      Max Tokens
                    </label>
                    <input
                      type="number"
                      step="32"
                      min="1"
                      value={maxTokens}
                      onChange={(e) => setMaxTokens(e.target.value)}
                      className="h-9 w-full rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] px-2.5 text-xs focus:border-[#0070F3] focus:outline-none"
                    />
                  </div>
                </div>
              )}
            </div>

            {validationError && (
              <p className="text-xs font-medium text-red-600">{validationError}</p>
            )}

            <div className="flex items-center gap-2">
              <Button type="submit" disabled={chatMutation.isPending}>
                <Send className="h-3.5 w-3.5" />
                {chatMutation.isPending ? "Routing & Generating..." : "Run Request"}
              </Button>
              <Button type="button" variant="secondary" onClick={handleClear}>
                <Eraser className="h-3.5 w-3.5" />
                Clear
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {lastResult && (
        <div className="space-y-4">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle>Response</CardTitle>
              <div className="flex items-center gap-2">
                {lastResult.cache_hit && (
                  <Badge variant="blue">
                    {lastResult.cache_type === "semantic" ? "Semantic Cache Hit" : "Exact Cache Hit"}
                  </Badge>
                )}
                {lastResult.routing.fallback_used && <Badge variant="warning">Fallback Used</Badge>}
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setRawView((v) => !v)}
                >
                  {rawView ? "Modular" : "Raw"}
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleCopy(lastResult.response, "response")}
                >
                  {copiedResponse ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                  {copiedResponse ? "Copied" : "Copy"}
                </Button>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              {rawView ? (
                <div className="whitespace-pre-wrap rounded-md border border-[var(--border-color)] bg-[var(--bg-page)] p-4 font-mono text-xs leading-relaxed">
                  {lastResult.response}
                </div>
              ) : (
                <ModularResponse content={lastResult.response} />
              )}

              {/* Concise routing summary */}
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Selected Model</p>
                  <p className="font-mono text-xs font-medium">{lastResult.routing.selected_model}</p>
                </div>
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Provider</p>
                  <p className="font-mono text-xs">{lastResult.routing.provider}</p>
                </div>
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Policy</p>
                  <p className="font-mono text-xs">{lastResult.routing.policy}</p>
                </div>
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Estimated / Recorded</p>
                  <p className="font-mono text-xs">
                    {formatCurrency(lastResult.estimated_cost)} /{" "}
                    {formatCurrency(lastResult.recorded_cost)}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Latency</p>
                  <p className="font-mono text-xs">{formatLatency(lastResult.latency_ms)}</p>
                </div>
                <div>
                  <p className="text-[11px] text-[var(--text-muted)]">Tokens</p>
                  <p className="font-mono text-xs">{formatTokens(lastResult.usage.total_tokens)}</p>
                </div>
              </div>

              {/* Feedback & Why was this model selected */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-color)] pt-3">
                <button
                  type="button"
                  onClick={() => setShowExplain((v) => !v)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-[#0070F3] hover:underline"
                >
                  {showExplain ? (
                    <ChevronDown className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" />
                  )}
                  Why was this model selected?
                </button>

                <div className="flex items-center gap-2">
                  <span className="text-xs text-[var(--text-muted)]">
                    {feedbackSent ? "Thanks for your feedback" : "Rate response:"}
                  </span>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={feedbackSent || feedbackMutation.isPending}
                    onClick={() =>
                      feedbackMutation.mutate({
                        request_id: lastResult.request_id,
                        rating: 5,
                        thumbs_up: true,
                      })
                    }
                    aria-label="Thumbs up"
                  >
                    <ThumbsUp className="h-3.5 w-3.5" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={feedbackSent || feedbackMutation.isPending}
                    onClick={() =>
                      feedbackMutation.mutate({
                        request_id: lastResult.request_id,
                        rating: 2,
                        thumbs_up: false,
                      })
                    }
                    aria-label="Thumbs down"
                  >
                    <ThumbsDown className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>

              {showExplain && (
                <div className="space-y-2 rounded-md border border-[var(--border-color)] bg-[var(--bg-subtle)] p-3 text-xs">
                  <p>
                    <span className="font-medium">Reason:</span> {lastResult.routing.reason}
                  </p>
                  {lastResult.routing.task_classification && (
                    <p>
                      <span className="font-medium">Detected Task:</span>{" "}
                      <span className="font-mono">
                        {lastResult.routing.task_classification.task}
                      </span>{" "}
                      (complexity:{" "}
                      <span className="font-mono">
                        {lastResult.routing.task_classification.complexity}
                      </span>
                      )
                    </p>
                  )}
                  <p>
                    <span className="font-medium">Eligible Candidates:</span>{" "}
                    <span className="font-mono">
                      {lastResult.routing.candidates.join(", ") || "none"}
                    </span>
                  </p>
                  {Object.keys(lastResult.routing.excluded).length > 0 && (
                    <div>
                      <span className="font-medium">Excluded Models:</span>
                      <ul className="mt-1 list-inside list-disc font-mono text-[11px] text-[var(--text-secondary)]">
                        {Object.entries(lastResult.routing.excluded).map(([k, v]) => (
                          <li key={k}>
                            {k}: {v}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {lastResult.routing.adaptive_scores &&
                    lastResult.routing.adaptive_scores.length > 0 && (
                      <div className="pt-1">
                        <span className="font-medium">Adaptive UCB Scores:</span>
                        <div className="mt-1 overflow-x-auto">
                          <table className="w-full text-left font-mono text-[11px]">
                            <thead>
                              <tr className="text-[var(--text-muted)]">
                                <th className="pr-3">Model</th>
                                <th className="pr-3">Base</th>
                                <th className="pr-3">Bonus</th>
                                <th className="pr-3">UCB</th>
                                <th>Samples</th>
                              </tr>
                            </thead>
                            <tbody>
                              {lastResult.routing.adaptive_scores.map((s) => (
                                <tr key={s.model_identifier}>
                                  <td className="pr-3">{s.model_identifier}</td>
                                  <td className="pr-3">{s.base_score.toFixed(3)}</td>
                                  <td className="pr-3">{s.exploration_bonus.toFixed(3)}</td>
                                  <td className="pr-3">{s.ucb_score.toFixed(3)}</td>
                                  <td>{s.sample_count}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
