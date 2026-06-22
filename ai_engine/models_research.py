"""
ai_engine/models_research.py
==============================
Research & Evaluation Database Models

These models form the backbone of the reproducible experimentation layer.
All AI decisions, scores, and interactions are stored here for:
  • Offline evaluation (Precision@K, Recall@K, F1, MAP, NDCG)
  • Forecasting evaluation (RMSE, MAE, MAPE)
  • Trust evolution tracking
  • Digital Twin adaptation accuracy
  • Multi-agent communication audit trail

Table design:
  • High-write tables use minimal FK constraints to reduce lock contention
  • All timestamps indexed for time-series queries
  • JSON fields used for flexible payload storage
"""
from __future__ import annotations

from django.db import models
from django.utils import timezone


# ── Agent Decision Log ─────────────────────────────────────────────────────────

class AgentDecisionLog(models.Model):
    """
    Logs every routing decision from the orchestrator.
    Enables analysis of intent classification accuracy and routing efficiency.
    """
    ROUTING_METHODS = [
        ("fast_path", "Fast Path (Keywords)"),
        ("llm", "Local LLM (Qwen)"),
        ("fallback", "Fallback (Default)"),
        ("gemini", "Gemini (Escalated)"),
    ]

    user_id         = models.IntegerField(db_index=True)
    query_text      = models.CharField(max_length=500)
    intent          = models.CharField(max_length=60, db_index=True)
    agent_type      = models.CharField(max_length=80, db_index=True)
    confidence      = models.FloatField(default=0.0)
    routing_method  = models.CharField(max_length=20, choices=ROUTING_METHODS)
    latency_ms      = models.FloatField(default=0.0)
    needs_gemini    = models.BooleanField(default=False)
    entities        = models.JSONField(default=list)
    created_at      = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_agent_decision_log"
        indexes = [
            models.Index(fields=["user_id", "created_at"]),
            models.Index(fields=["intent", "created_at"]),
            models.Index(fields=["routing_method", "confidence"]),
        ]
        verbose_name = "Agent Decision Log"
        verbose_name_plural = "Agent Decision Logs"

    def __str__(self):
        return f"[{self.routing_method}] {self.intent} ({self.confidence:.2f}) — user {self.user_id}"


# ── Recommendation Score Log ───────────────────────────────────────────────────

class RecommendationScoreLog(models.Model):
    """
    Stores full scoring breakdown for every recommendation generated.
    Used to compute Precision@K, Recall@K, MAP, NDCG, F1.
    """
    user_id              = models.IntegerField(db_index=True)
    product_id           = models.IntegerField(db_index=True)

    # Final scores
    final_score          = models.FloatField(default=0.0)
    trust_adjusted_score = models.FloatField(default=0.0)
    confidence           = models.FloatField(default=0.0)

    # Component scores (for ablation studies)
    user_preference_score  = models.FloatField(default=0.0)
    behavioral_similarity  = models.FloatField(default=0.0)
    product_quality_score  = models.FloatField(default=0.0)
    popularity_score       = models.FloatField(default=0.0)
    seasonal_score         = models.FloatField(default=0.0)

    # Explainability data
    reasoning_chain      = models.JSONField(default=list)
    matched_signals      = models.JSONField(default=list)

    # Evaluation ground truth (filled in after interaction)
    was_clicked          = models.BooleanField(null=True, blank=True)
    led_to_purchase      = models.BooleanField(null=True, blank=True)
    user_rating          = models.SmallIntegerField(null=True, blank=True)

    created_at           = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_recommendation_score_log"
        indexes = [
            models.Index(fields=["user_id", "created_at"]),
            models.Index(fields=["product_id", "final_score"]),
            models.Index(fields=["user_id", "product_id"]),
        ]
        verbose_name = "Recommendation Score Log"
        verbose_name_plural = "Recommendation Score Logs"

    def __str__(self):
        return f"User {self.user_id} → Product {self.product_id} (score={self.final_score:.3f})"


# ── Recommendation Interaction Log ────────────────────────────────────────────

class RecommendationInteractionLog(models.Model):
    """
    Tracks what users did with recommendations: viewed, clicked, purchased, rejected.
    Ground truth for acceptance rate and conversion rate metrics.
    """
    ACTION_CHOICES = [
        ("viewed",    "Viewed"),
        ("clicked",   "Clicked"),
        ("purchased", "Purchased"),
        ("rejected",  "Rejected / Ignored"),
    ]

    user_id    = models.IntegerField(db_index=True)
    product_id = models.IntegerField(db_index=True)
    action     = models.CharField(max_length=20, choices=ACTION_CHOICES, db_index=True)
    session_id = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_recommendation_interaction_log"
        indexes = [
            models.Index(fields=["user_id", "action"]),
            models.Index(fields=["product_id", "action"]),
        ]
        verbose_name = "Recommendation Interaction Log"
        verbose_name_plural = "Recommendation Interaction Logs"

    def __str__(self):
        return f"User {self.user_id} {self.action} product {self.product_id}"


# ── Digital Twin Change Log ────────────────────────────────────────────────────

class DigitalTwinChangeLog(models.Model):
    """
    Audit trail for every Digital Twin profile update.
    Used to measure Preference Prediction Accuracy and Adaptation Accuracy.
    """
    REASON_CHOICES = [
        ("full_rebuild",         "Full Rebuild (post-order)"),
        ("lightweight_update",   "Lightweight Update (post-message)"),
        ("manual_refresh",       "Manual Refresh"),
        ("scheduled_refresh",    "Scheduled Refresh"),
    ]

    user_id         = models.IntegerField(db_index=True)
    profile_summary = models.JSONField(default=dict)
    reason          = models.CharField(
        max_length=40,
        choices=REASON_CHOICES,
        default="full_rebuild",
        db_index=True,
    )
    created_at      = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_digital_twin_change_log"
        indexes = [
            models.Index(fields=["user_id", "created_at"]),
        ]
        verbose_name = "Digital Twin Change Log"
        verbose_name_plural = "Digital Twin Change Logs"

    def __str__(self):
        return f"TwinUpdate user={self.user_id} reason={self.reason}"


# ── Agent Communication Log ────────────────────────────────────────────────────

class AgentCommunicationLog(models.Model):
    """
    Records multi-agent collaboration messages.
    Example: DiseaseAgent → MarketplaceAgent → RecommendationAgent

    Enables analysis of agent coordination patterns.
    """
    from_agent       = models.CharField(max_length=80, db_index=True)
    to_agent         = models.CharField(max_length=80, db_index=True)
    message_type     = models.CharField(max_length=80)   # e.g. "disease_context_pass"
    payload_summary  = models.JSONField(default=dict)
    user_id          = models.IntegerField(null=True, blank=True, db_index=True)
    created_at       = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_agent_communication_log"
        indexes = [
            models.Index(fields=["from_agent", "to_agent"]),
            models.Index(fields=["created_at"]),
        ]
        verbose_name = "Agent Communication Log"
        verbose_name_plural = "Agent Communication Logs"

    def __str__(self):
        return f"{self.from_agent} → {self.to_agent}: {self.message_type}"


# ── Forecast Log ──────────────────────────────────────────────────────────────

class ForecastLog(models.Model):
    """
    Stores forecast model outputs and actual outcomes for RMSE/MAE/MAPE evaluation.
    Actual values filled in retrospectively after the forecast period.
    """
    MODEL_CHOICES = [
        ("xgboost",  "XGBoost"),
        ("lightgbm", "LightGBM"),
        ("prophet",  "Prophet"),
        ("ensemble", "Ensemble (all three)"),
    ]

    model_name              = models.CharField(max_length=20, choices=MODEL_CHOICES)
    product_id              = models.IntegerField(null=True, blank=True, db_index=True)
    merchant_id             = models.IntegerField(null=True, blank=True, db_index=True)
    forecast_horizon_days   = models.IntegerField(default=30)
    predicted_value         = models.FloatField()
    confidence_interval     = models.JSONField(default=dict)   # {"lower": X, "upper": Y}

    # Evaluation (filled retrospectively)
    actual_value            = models.FloatField(null=True, blank=True)
    rmse                    = models.FloatField(null=True, blank=True)
    mae                     = models.FloatField(null=True, blank=True)
    mape                    = models.FloatField(null=True, blank=True)

    created_at              = models.DateTimeField(auto_now_add=True, db_index=True)
    evaluated_at            = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "research_forecast_log"
        indexes = [
            models.Index(fields=["model_name", "created_at"]),
            models.Index(fields=["product_id", "created_at"]),
        ]
        verbose_name = "Forecast Log"
        verbose_name_plural = "Forecast Logs"

    def __str__(self):
        return (
            f"{self.model_name} forecast: predicted={self.predicted_value:.2f}"
            f"{f', actual={self.actual_value:.2f}' if self.actual_value else ''}"
        )

    def compute_errors(self) -> None:
        """Compute RMSE, MAE, MAPE once actual value is known."""
        if self.actual_value is None:
            return
        import math
        error = self.predicted_value - self.actual_value
        self.mae = abs(error)
        self.rmse = math.sqrt(error ** 2)
        if self.actual_value != 0:
            self.mape = abs(error / self.actual_value) * 100
        self.evaluated_at = timezone.now()
        self.save(update_fields=["mae", "rmse", "mape", "evaluated_at"])


# ── User Feedback Log ─────────────────────────────────────────────────────────

class UserFeedbackLog(models.Model):
    """
    Explicit user feedback on recommendations and products.
    Used to compute user satisfaction rate and update Trust Profiles.
    """
    FEEDBACK_TYPES = [
        ("recommendation_helpful",   "Recommendation Helpful"),
        ("recommendation_unhelpful", "Recommendation Unhelpful"),
        ("product_review",           "Product Review"),
        ("chat_helpful",             "Chat Response Helpful"),
        ("chat_unhelpful",           "Chat Response Unhelpful"),
    ]

    user_id       = models.IntegerField(db_index=True)
    feedback_type = models.CharField(max_length=40, choices=FEEDBACK_TYPES, db_index=True)
    target_id     = models.IntegerField(null=True, blank=True)  # product_id or message_id
    rating        = models.SmallIntegerField()   # 1–5
    comment       = models.CharField(max_length=500, blank=True)
    created_at    = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "research_user_feedback_log"
        indexes = [
            models.Index(fields=["user_id", "feedback_type"]),
            models.Index(fields=["created_at"]),
        ]
        verbose_name = "User Feedback Log"
        verbose_name_plural = "User Feedback Logs"

    def __str__(self):
        return f"User {self.user_id} {self.feedback_type} rating={self.rating}"
