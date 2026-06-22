"""
ai_engine/research/logger.py
==============================
Research Logging Layer — Reproducible Experimentation

Stores every AI decision, score, and behavioral signal in PostgreSQL
for offline evaluation, ablation studies, and academic publication.

Logs:
  • Agent routing decisions (intent, confidence, method)
  • Recommendation scores (all 5 components + final)
  • Trust scores per interaction
  • Digital Twin change events
  • User feedback signals
  • Forecast model outputs
  • Agent-to-agent communications

All logs are designed for:
  • Precision@K, Recall@K, NDCG evaluation
  • Trust score evolution tracking
  • Digital Twin adaptation accuracy
  • Reproducible experiment replay

Research contribution:
  "Research Logging Layer for Reproducible Multi-Agent Experiments"
"""
from __future__ import annotations

import json
import logging
from typing import Optional

from django.utils import timezone

logger = logging.getLogger(__name__)


class ResearchLogger:
    """
    Singleton-style research logging helper.
    All methods are classmethods — no instantiation needed.
    Silently swallows errors to never interrupt production flow.
    """

    # ── Agent Decision Log ─────────────────────────────────────────────────────

    @classmethod
    def log_agent_decision(
        cls,
        user_id: int,
        query: str,
        intent: str,
        agent_type: str,
        confidence: float,
        routing_method: str,
        latency_ms: float,
        needs_gemini: bool = False,
        entities: Optional[list] = None,
    ) -> None:
        """Log an agent routing decision."""
        try:
            from ai_engine.models_research import AgentDecisionLog
            AgentDecisionLog.objects.create(
                user_id=user_id,
                query_text=query[:500],
                intent=intent,
                agent_type=agent_type,
                confidence=confidence,
                routing_method=routing_method,
                latency_ms=latency_ms,
                needs_gemini=needs_gemini,
                entities=entities or [],
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_agent_decision error: %s", exc)

    # ── Recommendation Score Log ───────────────────────────────────────────────

    @classmethod
    def log_recommendation_score(
        cls,
        user_id: int,
        product_id: int,
        scores: dict,
    ) -> None:
        """Log recommendation scores for evaluation (Precision@K, NDCG, etc.)."""
        try:
            from ai_engine.models_research import RecommendationScoreLog
            RecommendationScoreLog.objects.create(
                user_id=user_id,
                product_id=product_id,
                final_score=scores.get("final_score", 0),
                trust_adjusted_score=scores.get("trust_adjusted_score", 0),
                confidence=scores.get("confidence", 0),
                user_preference_score=scores.get("component_scores", {}).get("user_preference", 0),
                behavioral_similarity=scores.get("component_scores", {}).get("behavioral_similarity", 0),
                product_quality_score=scores.get("component_scores", {}).get("product_quality", 0),
                popularity_score=scores.get("component_scores", {}).get("popularity", 0),
                seasonal_score=scores.get("component_scores", {}).get("seasonal_relevance", 0),
                reasoning_chain=scores.get("reasoning_chain", []),
                matched_signals=scores.get("matched_signals", []),
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_recommendation_score error: %s", exc)

    # ── Recommendation Feedback ────────────────────────────────────────────────

    @classmethod
    def log_recommendation_interaction(
        cls,
        user_id: int,
        product_id: int,
        action: str,  # "viewed" | "clicked" | "purchased" | "rejected"
        session_id: Optional[int] = None,
    ) -> None:
        """Track whether a recommendation was acted upon."""
        try:
            from ai_engine.models_research import RecommendationInteractionLog
            RecommendationInteractionLog.objects.create(
                user_id=user_id,
                product_id=product_id,
                action=action,
                session_id=session_id,
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_recommendation_interaction error: %s", exc)

    # ── Digital Twin Change Log ────────────────────────────────────────────────

    @classmethod
    def log_twin_update(
        cls,
        user_id: int,
        profile_summary: dict,
        reason: str,
    ) -> None:
        """Log Digital Twin profile change for adaptation accuracy tracking."""
        try:
            from ai_engine.models_research import DigitalTwinChangeLog
            DigitalTwinChangeLog.objects.create(
                user_id=user_id,
                profile_summary=profile_summary,
                reason=reason,
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_twin_update error: %s", exc)

    # ── Agent Communication Log ────────────────────────────────────────────────

    @classmethod
    def log_agent_communication(
        cls,
        from_agent: str,
        to_agent: str,
        message_type: str,
        payload_summary: dict,
        user_id: Optional[int] = None,
    ) -> None:
        """
        Log multi-agent collaboration.
        Example: DiseaseAgent → MarketplaceAgent → RecommendationAgent
        """
        try:
            from ai_engine.models_research import AgentCommunicationLog
            AgentCommunicationLog.objects.create(
                from_agent=from_agent,
                to_agent=to_agent,
                message_type=message_type,
                payload_summary=payload_summary,
                user_id=user_id,
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_agent_communication error: %s", exc)

    # ── Forecast Log ──────────────────────────────────────────────────────────

    @classmethod
    def log_forecast(
        cls,
        model_name: str,
        product_id: Optional[int],
        merchant_id: Optional[int],
        forecast_horizon_days: int,
        predicted_value: float,
        confidence_interval: dict,
        actual_value: Optional[float] = None,
        rmse: Optional[float] = None,
        mae: Optional[float] = None,
        mape: Optional[float] = None,
    ) -> None:
        """Log a forecasting model output for RMSE/MAE/MAPE evaluation."""
        try:
            from ai_engine.models_research import ForecastLog
            ForecastLog.objects.create(
                model_name=model_name,
                product_id=product_id,
                merchant_id=merchant_id,
                forecast_horizon_days=forecast_horizon_days,
                predicted_value=predicted_value,
                confidence_interval=confidence_interval,
                actual_value=actual_value,
                rmse=rmse,
                mae=mae,
                mape=mape,
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_forecast error: %s", exc)

    # ── User Feedback Log ─────────────────────────────────────────────────────

    @classmethod
    def log_user_feedback(
        cls,
        user_id: int,
        feedback_type: str,   # "recommendation_helpful" | "recommendation_unhelpful" | "review"
        target_id: Optional[int],
        rating: int,          # 1–5
        comment: str = "",
    ) -> None:
        """Log explicit user feedback for trust score computation."""
        try:
            from ai_engine.models_research import UserFeedbackLog
            UserFeedbackLog.objects.create(
                user_id=user_id,
                feedback_type=feedback_type,
                target_id=target_id,
                rating=rating,
                comment=comment[:500],
            )
        except Exception as exc:
            logger.debug("ResearchLogger.log_user_feedback error: %s", exc)

    # ── Query helpers (for Digital Twin profile building) ─────────────────────

    @classmethod
    def get_recommendation_logs(cls, user) -> list:
        """Retrieve recommendation interaction logs for trust profile building."""
        try:
            from ai_engine.models_research import RecommendationInteractionLog
            logs = (
                RecommendationInteractionLog.objects
                .filter(user_id=user.id)
                .values("product_id", "action", "created_at")
                .order_by("-created_at")[:100]
            )
            result = []
            for log in logs:
                result.append({
                    "product_id": log["product_id"],
                    "was_accepted": log["action"] in ("clicked", "purchased"),
                    "led_to_purchase": log["action"] == "purchased",
                    "timestamp": str(log["created_at"]),
                })
            return result
        except Exception:
            return []

    @classmethod
    def get_feedback_logs(cls, user) -> list:
        """Retrieve user feedback for trust profile building."""
        try:
            from ai_engine.models_research import UserFeedbackLog
            return list(
                UserFeedbackLog.objects
                .filter(user_id=user.id)
                .values("rating", "feedback_type", "created_at")
                .order_by("-created_at")[:50]
            )
        except Exception:
            return []

    @classmethod
    def get_query_history(cls, user) -> list:
        """Retrieve query history for behavioral profile building."""
        try:
            from ai_engine.models_research import AgentDecisionLog
            return list(
                AgentDecisionLog.objects
                .filter(user_id=user.id)
                .values("query_text", "intent", "confidence", "created_at")
                .order_by("-created_at")[:50]
            )
        except Exception:
            return []
