import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

TaskCategory = Literal[
    "general",
    "coding",
    "reasoning",
    "mathematics",
    "summarization",
    "creative",
    "extraction",
]
TaskComplexity = Literal["low", "medium", "high"]
QualityTier = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class TaskClassification:
    task: TaskCategory
    complexity: TaskComplexity
    reasoning_required: bool
    capabilities_required: list[str] = field(default_factory=lambda: ["chat"])
    minimum_quality: QualityTier = "low"
    confidence: float = 0.8
    fallback_used: bool = False


class TaskClassifier(Protocol):
    def classify(self, prompt: str) -> TaskClassification: ...


class RuleBasedTaskClassifier:
    """Fast, deterministic keyword/heuristic task classifier (<1ms, no LLM calls)."""

    _PATTERNS: tuple[tuple[TaskCategory, tuple[str, ...]], ...] = (
        (
            "coding",
            (
                "python",
                "javascript",
                "typescript",
                "sql",
                "code",
                "function",
                "class ",
                "def ",
                "bug",
                "debug",
                "refactor",
                "algorithm",
                "regex",
                "api",
                "html",
                "css",
                "compile",
                "stack trace",
            ),
        ),
        (
            "mathematics",
            (
                "solve",
                "equation",
                "integral",
                "derivative",
                "matrix",
                "probability",
                "calculate",
                "compute",
                "algebra",
                "geometry",
                "theorem",
                "prime",
                "sum of",
                "percentage",
                "%",
            ),
        ),
        (
            "summarization",
            (
                "summarize",
                "summary",
                "tldr",
                "tl;dr",
                "condense",
                "key points",
                "bullet points",
                "recap",
                "overview of",
            ),
        ),
        (
            "extraction",
            (
                "extract",
                "parse",
                "json",
                "csv",
                "table",
                "entities",
                "key-value",
                "schema",
                "structured",
                "list all",
            ),
        ),
        (
            "creative",
            (
                "story",
                "poem",
                "haiku",
                "essay",
                "write a",
                "creative",
                "fiction",
                "dialogue",
                "tagline",
                "slogan",
                "brainstorm",
            ),
        ),
        (
            "reasoning",
            (
                "why",
                "compare",
                "contrast",
                "analyze",
                "analyse",
                "evaluate",
                "trade-off",
                "tradeoff",
                "pros and cons",
                "explain how",
                "deduce",
                "infer",
                "prove",
            ),
        ),
    )

    _MATH_EXPR_RE = re.compile(r"\b\d+\s*[\+\-\*/\^=]\s*\d+\b")

    def classify(self, prompt: str) -> TaskClassification:
        text = prompt.strip().lower()
        words = text.split()
        word_count = len(words)

        scores: dict[TaskCategory, int] = {
            "general": 0,
            "coding": 0,
            "reasoning": 0,
            "mathematics": 0,
            "summarization": 0,
            "creative": 0,
            "extraction": 0,
        }

        for category, keywords in self._PATTERNS:
            for kw in keywords:
                if kw in text:
                    scores[category] += 1

        if self._MATH_EXPR_RE.search(text):
            scores["mathematics"] += 2
        if "```" in text:
            scores["coding"] += 2

        best_task: TaskCategory = "general"
        best_score = 0
        for category in (
            "coding",
            "mathematics",
            "extraction",
            "summarization",
            "creative",
            "reasoning",
        ):
            if scores[category] > best_score:
                best_score = scores[category]
                best_task = category

        # Complexity estimation
        if word_count >= 45 or best_score >= 3 or "step by step" in text or "architecture" in text:
            complexity: TaskComplexity = "high"
        elif word_count >= 12 or best_score >= 1:
            complexity = "medium"
        else:
            complexity = "low"

        reasoning_required = best_task in ("reasoning", "mathematics", "coding") or (
            complexity == "high"
        )

        # Keep capabilities aligned with existing registry capabilities ("chat", "tools")
        # while exposing task-appropriate capability hints when needed.
        capabilities = ["chat"]
        if best_task == "coding" and ("tool" in text or "function call" in text):
            capabilities.append("tools")

        if complexity == "high" and best_task in ("reasoning", "mathematics", "coding"):
            minimum_quality: QualityTier = "high"
        elif complexity in ("medium", "high"):
            minimum_quality = "medium"
        else:
            minimum_quality = "low"

        confidence = min(0.95, 0.55 + 0.15 * best_score) if best_score > 0 else 0.5
        return TaskClassification(
            task=best_task,
            complexity=complexity,
            reasoning_required=reasoning_required,
            capabilities_required=capabilities,
            minimum_quality=minimum_quality,
            confidence=round(confidence, 2),
            fallback_used=False,
        )


def safe_classify(classifier: TaskClassifier | None, prompt: str) -> TaskClassification:
    """Classify prompt with guaranteed fallback if classifier is disabled or errors."""
    if classifier is None:
        return TaskClassification(
            task="general",
            complexity="medium",
            reasoning_required=False,
            capabilities_required=["chat"],
            minimum_quality="low",
            confidence=0.0,
            fallback_used=True,
        )
    try:
        return classifier.classify(prompt)
    except Exception:
        return TaskClassification(
            task="general",
            complexity="medium",
            reasoning_required=False,
            capabilities_required=["chat"],
            minimum_quality="low",
            confidence=0.0,
            fallback_used=True,
        )
