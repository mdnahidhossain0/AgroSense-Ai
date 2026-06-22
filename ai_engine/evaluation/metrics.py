"""
ai_engine/evaluation/metrics.py
=================================
Evaluation Framework — Research-Grade Metrics

Computes all evaluation metrics defined in the research design:

Recommendation:
  • Precision@K     — fraction of top-K recs that are relevant
  • Recall@K        — fraction of relevant items in top-K
  • F1@K            — harmonic mean of Precision@K and Recall@K
  • MAP@K           — mean average precision
  • NDCG@K          — normalized discounted cumulative gain

Forecasting:
  • RMSE            — root mean squared error
  • MAE             — mean absolute error
  • MAPE            — mean absolute percentage error

Trust:
  • User Trust Score Evolution
  • Recommendation Acceptance Rate

Digital Twin:
  • Preference Prediction Accuracy
  • Adaptation Accuracy (profile drift after interaction)

Usage:
    from ai_engine.evaluation.metrics import EvaluationFramework
    results = EvaluationFramework.compute_recommendation_metrics(user_id=1, k=5)
"""
from __future__ import annotations

import logging
import math
from typing import Optional

logger = logging.getLogger(__name__)


class RecommendationMetrics:
    """Computes standard IR metrics for recommendation evaluation."""

    @staticmethod
    def precision_at_k(recommended_ids: list[int], relevant_ids: set[int], k: int) -> float:
        """
        Precision@K: what fraction of top-K recommendations are relevant.
        P@K = |relevant ∩ top-K| / K
        """
        if k <= 0:
            return 0.0
        top_k = recommended_ids[:k]
        hits = sum(1 for r in top_k if r in relevant_ids)
        return round(hits / k, 4)

    @staticmethod
    def recall_at_k(recommended_ids: list[int], relevant_ids: set[int], k: int) -> float:
        """
        Recall@K: what fraction of all relevant items appear in top-K.
        R@K = |relevant ∩ top-K| / |relevant|
        """
        if not relevant_ids:
            return 0.0
        top_k = recommended_ids[:k]
        hits = sum(1 for r in top_k if r in relevant_ids)
        return round(hits / len(relevant_ids), 4)

    @staticmethod
    def f1_at_k(recommended_ids: list[int], relevant_ids: set[int], k: int) -> float:
        """
        F1@K: harmonic mean of Precision@K and Recall@K.
        F1 = 2 × P × R / (P + R)
        """
        p = RecommendationMetrics.precision_at_k(recommended_ids, relevant_ids, k)
        r = RecommendationMetrics.recall_at_k(recommended_ids, relevant_ids, k)
        if p + r == 0:
            return 0.0
        return round(2 * p * r / (p + r), 4)

    @staticmethod
    def average_precision_at_k(recommended_ids: list[int], relevant_ids: set[int], k: int) -> float:
        """
        Average Precision@K: area under the precision-recall curve up to K.
        AP@K = sum(P@i × rel_i) / |relevant|
        """
        if not relevant_ids:
            return 0.0
        score = 0.0
        hits = 0
        for i, item_id in enumerate(recommended_ids[:k], start=1):
            if item_id in relevant_ids:
                hits += 1
                score += hits / i
        return round(score / min(len(relevant_ids), k), 4)

    @staticmethod
    def ndcg_at_k(recommended_ids: list[int], relevant_ids: set[int], k: int,
                  relevance_scores: Optional[dict] = None) -> float:
        """
        NDCG@K: Normalized Discounted Cumulative Gain.
        Rewards putting highly relevant items earlier in the list.

        Args:
            recommended_ids: ordered list of recommended product IDs
            relevant_ids: set of actually relevant product IDs (ground truth)
            k: cutoff rank
            relevance_scores: optional dict {product_id: relevance_score} for graded relevance
        """
        def gain(item_id: int) -> float:
            if relevance_scores and item_id in relevance_scores:
                return float(relevance_scores[item_id])
            return 1.0 if item_id in relevant_ids else 0.0

        # DCG
        dcg = 0.0
        for i, item_id in enumerate(recommended_ids[:k], start=1):
            rel = gain(item_id)
            dcg += rel / math.log2(i + 1)

        # Ideal DCG (IDCG): all relevant items sorted by relevance
        if relevance_scores:
            ideal_rels = sorted(
                [relevance_scores.get(r, 0) for r in relevant_ids],
                reverse=True
            )[:k]
        else:
            ideal_rels = [1.0] * min(len(relevant_ids), k)

        idcg = sum(r / math.log2(i + 2) for i, r in enumerate(ideal_rels))

        if idcg == 0:
            return 0.0
        return round(dcg / idcg, 4)

    @classmethod
    def compute_all(
        cls,
        recommended_ids: list[int],
        relevant_ids: set[int],
        k: int = 5,
    ) -> dict:
        """Compute all recommendation metrics at once."""
        return {
            f"precision@{k}": cls.precision_at_k(recommended_ids, relevant_ids, k),
            f"recall@{k}": cls.recall_at_k(recommended_ids, relevant_ids, k),
            f"f1@{k}": cls.f1_at_k(recommended_ids, relevant_ids, k),
            f"map@{k}": cls.average_precision_at_k(recommended_ids, relevant_ids, k),
            f"ndcg@{k}": cls.ndcg_at_k(recommended_ids, relevant_ids, k),
            "relevant_count": len(relevant_ids),
            "recommended_count": len(recommended_ids[:k]),
        }


class ForecastingMetrics:
    """Computes regression metrics for forecasting evaluation."""

    @staticmethod
    def rmse(actual: list[float], predicted: list[float]) -> float:
        """Root Mean Squared Error."""
        if not actual or len(actual) != len(predicted):
            return float("nan")
        mse = sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual)
        return round(math.sqrt(mse), 4)

    @staticmethod
    def mae(actual: list[float], predicted: list[float]) -> float:
        """Mean Absolute Error."""
        if not actual or len(actual) != len(predicted):
            return float("nan")
        return round(sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual), 4)

    @staticmethod
    def mape(actual: list[float], predicted: list[float]) -> float:
        """
        Mean Absolute Percentage Error.
        Skips zero-actual entries to avoid division by zero.
        """
        if not actual or len(actual) != len(predicted):
            return float("nan")
        errors = []
        for a, p in zip(actual, predicted):
            if a != 0:
                errors.append(abs((a - p) / a) * 100)
        return round(sum(errors) / len(errors), 2) if errors else float("nan")

    @classmethod
    def compute_all(cls, actual: list[float], predicted: list[float]) -> dict:
        """Compute all forecasting metrics at once."""
        return {
            "rmse": cls.rmse(actual, predicted),
            "mae": cls.mae(actual, predicted),
            "mape": cls.mape(actual, predicted),
            "n_samples": len(actual),
        }


class TrustMetrics:
    """Computes trust evolution and acceptance rate metrics."""

    @staticmethod
    def acceptance_rate(user_id: int) -> float:
        """
        Fraction of recommendations that were clicked or purchased.
        acceptance_rate = (clicked + purchased) / total_shown
        """
        try:
            from ai_engine.models_research import RecommendationInteractionLog
            total = RecommendationInteractionLog.objects.filter(user_id=user_id).count()
            accepted = RecommendationInteractionLog.objects.filter(
                user_id=user_id,
                action__in=["clicked", "purchased"]
            ).count()
            return round(accepted / total, 4) if total > 0 else 0.0
        except Exception:
            return 0.0

    @staticmethod
    def trust_score_evolution(user_id: int, last_n: int = 10) -> list[dict]:
        """
        Return trust score history for a user (last N Twin updates).
        Used to track how trust evolves over time.
        """
        try:
            from ai_engine.models_research import DigitalTwinChangeLog
            logs = (
                DigitalTwinChangeLog.objects
                .filter(user_id=user_id)
                .order_by("-created_at")[:last_n]
                .values("profile_summary", "created_at", "reason")
            )
            return [
                {
                    "timestamp": str(log["created_at"]),
                    "trust_score": log["profile_summary"].get("trust_score", 0),
                    "reason": log["reason"],
                }
                for log in logs
            ]
        except Exception:
            return []


class DigitalTwinMetrics:
    """Metrics for Digital Twin adaptation accuracy."""

    @staticmethod
    def preference_prediction_accuracy(user_id: int, k: int = 5) -> float:
        """
        How often the predicted top-K category preferences match actual purchases.
        preference_accuracy = |predicted_cats ∩ purchased_cats| / k
        """
        try:
            from ai_engine.models import DigitalTwin
            from orders.models import OrderItem
            from django.utils import timezone
            from datetime import timedelta

            twin = DigitalTwin.objects.filter(user_id=user_id).first()
            if not twin:
                return 0.0

            predicted_cats = set(twin.preferred_categories[:k])

            # Actual purchases in last 30 days
            cutoff = timezone.now() - timedelta(days=30)
            actual_cats = set(
                OrderItem.objects
                .filter(order__customer_id=user_id, order__created_at__gte=cutoff)
                .select_related("product__category")
                .values_list("product__category__name", flat=True)
                .distinct()
            )

            if not actual_cats:
                return 0.0  # No data to evaluate

            hits = predicted_cats & actual_cats
            return round(len(hits) / k, 4)
        except Exception:
            return 0.0

    @staticmethod
    def adaptation_accuracy(user_id: int) -> float:
        """
        Measure how much the Digital Twin adapts after new interactions.
        Higher is better (profile evolves to reflect actual behavior).
        """
        try:
            from ai_engine.models_research import DigitalTwinChangeLog
            logs = list(
                DigitalTwinChangeLog.objects
                .filter(user_id=user_id)
                .order_by("-created_at")[:5]
                .values("profile_summary")
            )

            if len(logs) < 2:
                return 0.0

            # Compare trust score evolution
            recent_trust = logs[0]["profile_summary"].get("trust_score", 0)
            older_trust = logs[-1]["profile_summary"].get("trust_score", 0)

            # Normalize: if trust is improving, adaptation is working
            if older_trust == 0:
                return 0.5
            drift = abs(recent_trust - older_trust) / max(older_trust, 0.01)
            return round(min(drift, 1.0), 4)
        except Exception:
            return 0.0


class EvaluationFramework:
    """
    Top-level evaluation framework.
    Provides unified interface for all metric computations.
    """

    rec_metrics = RecommendationMetrics()
    forecast_metrics = ForecastingMetrics()
    trust_metrics = TrustMetrics()
    twin_metrics = DigitalTwinMetrics()

    @classmethod
    def compute_recommendation_metrics(cls, user_id: int, k: int = 5) -> dict:
        """
        Compute all recommendation metrics for a user using interaction logs as ground truth.
        Relevant items = products that were clicked or purchased after being recommended.
        """
        try:
            from ai_engine.models_research import (
                RecommendationScoreLog, RecommendationInteractionLog
            )

            # Recommended product IDs (ordered by score)
            scored = (
                RecommendationScoreLog.objects
                .filter(user_id=user_id)
                .order_by("-final_score")
                .values_list("product_id", flat=True)[:k * 2]
            )
            recommended_ids = list(scored)

            # Relevant items = purchased
            relevant_ids = set(
                RecommendationInteractionLog.objects
                .filter(user_id=user_id, action="purchased")
                .values_list("product_id", flat=True)
            )

            metrics = RecommendationMetrics.compute_all(recommended_ids, relevant_ids, k)
            metrics["acceptance_rate"] = TrustMetrics.acceptance_rate(user_id)
            return metrics

        except Exception as exc:
            logger.warning("EvaluationFramework.compute_recommendation_metrics error: %s", exc)
            return {}

    @classmethod
    def compute_forecasting_metrics(cls, model_name: Optional[str] = None) -> dict:
        """
        Compute RMSE/MAE/MAPE for forecasts that have actual values recorded.
        """
        try:
            from ai_engine.models_research import ForecastLog
            qs = ForecastLog.objects.filter(actual_value__isnull=False)
            if model_name:
                qs = qs.filter(model_name=model_name)

            records = list(qs.values("predicted_value", "actual_value", "model_name"))
            if not records:
                return {"error": "No evaluated forecasts found"}

            actual = [r["actual_value"] for r in records]
            predicted = [r["predicted_value"] for r in records]

            return {
                **ForecastingMetrics.compute_all(actual, predicted),
                "model_name": model_name or "all",
                "sample_count": len(records),
            }
        except Exception as exc:
            logger.warning("EvaluationFramework.compute_forecasting_metrics error: %s", exc)
            return {}

    @classmethod
    def compute_twin_metrics(cls, user_id: int) -> dict:
        """Compute Digital Twin quality metrics for a user."""
        return {
            "preference_prediction_accuracy": DigitalTwinMetrics.preference_prediction_accuracy(user_id),
            "adaptation_accuracy": DigitalTwinMetrics.adaptation_accuracy(user_id),
            "trust_score_history": TrustMetrics.trust_score_evolution(user_id),
            "acceptance_rate": TrustMetrics.acceptance_rate(user_id),
        }

    @classmethod
    def full_system_report(cls, user_id: int, k: int = 5) -> dict:
        """Generate a complete evaluation report for research publication."""
        return {
            "user_id": user_id,
            "recommendation_metrics": cls.compute_recommendation_metrics(user_id, k),
            "twin_metrics": cls.compute_twin_metrics(user_id),
            "forecasting_metrics": cls.compute_forecasting_metrics(),
            "k": k,
        }
