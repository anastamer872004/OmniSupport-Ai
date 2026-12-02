"""Information Retrieval and AI Pipeline evaluation metric calculators."""

import math
import re

CITATION_TAG_RE = re.compile(r"\[source:([a-z0-9\-_]+)\]")


class IRMetricsCalculator:
    """Computes Recall@K, MRR, and NDCG@K over ranked retrieved document slugs."""

    @staticmethod
    def recall_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
        """Return 1.0 if any relevant document appears in the top-k results, else 0.0."""
        if not relevant:
            return 1.0
        top_k = set(retrieved[:k])
        return 1.0 if top_k.intersection(relevant) else 0.0

    @staticmethod
    def reciprocal_rank(retrieved: list[str], relevant: set[str]) -> float:
        """Return 1 / rank of the first relevant document, or 0.0 if absent."""
        for idx, slug in enumerate(retrieved, start=1):
            if slug in relevant:
                return 1.0 / idx
        return 0.0

    @staticmethod
    def ndcg_at_k(retrieved: list[str], relevant: set[str], k: int) -> float:
        """Compute Normalized Discounted Cumulative Gain at cutoff k."""
        if not relevant:
            return 1.0
        dcg = 0.0
        seen: set[str] = set()
        for idx, slug in enumerate(retrieved[:k], start=1):
            if slug in relevant and slug not in seen:
                dcg += 1.0 / math.log2(idx + 1)
                seen.add(slug)

        ideal_hits = min(k, len(relevant))
        idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_hits + 1))
        return round(dcg / idcg, 6) if idcg > 0 else 0.0


class PipelineMetricsCalculator:
    """Computes classification F1, escalation precision/recall, faithfulness, and latency."""

    @staticmethod
    def macro_f1(expected: list[str], predicted: list[str]) -> float:
        """Compute unweighted macro-averaged F1 across all expected classes."""
        labels = sorted(set(expected))
        if not labels:
            return 0.0
        f1_scores: list[float] = []
        for label in labels:
            pairs = list(zip(expected, predicted, strict=True))
            tp = sum(1 for e, p in pairs if e == label and p == label)
            fp = sum(1 for e, p in pairs if e != label and p == label)
            fn = sum(1 for e, p in pairs if e == label and p != label)
            denom = 2 * tp + fp + fn
            f1_scores.append((2 * tp / denom) if denom > 0 else 0.0)
        return round(sum(f1_scores) / len(f1_scores), 4)

    @staticmethod
    def binary_precision_recall(
        expected: list[bool], predicted: list[bool]
    ) -> tuple[float, float]:
        """Compute binary precision and recall for escalation or guardrail detection."""
        tp = sum(1 for e, p in zip(expected, predicted, strict=True) if e and p)
        fp = sum(1 for e, p in zip(expected, predicted, strict=True) if (not e) and p)
        fn = sum(1 for e, p in zip(expected, predicted, strict=True) if e and (not p))
        precision = (tp / (tp + fp)) if (tp + fp) > 0 else 1.0
        recall = (tp / (tp + fn)) if (tp + fn) > 0 else 1.0
        return round(precision, 4), round(recall, 4)

    @staticmethod
    def verify_citation_faithfulness(reply_text: str, retrieved_slugs: set[str]) -> bool:
        """Ensure every inline [source:<slug>] in the reply matches a retrieved chunk."""
        cited = set(CITATION_TAG_RE.findall(reply_text))
        if not retrieved_slugs:
            return len(cited) == 0
        return bool(cited) and cited.issubset(retrieved_slugs)

    @staticmethod
    def percentile(values: list[float], pct: float) -> float:
        """Compute nearest-rank percentile (e.g., 50 or 95) for latency reporting."""
        if not values:
            return 0.0
        ordered = sorted(values)
        index = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
        return round(ordered[index], 3)
