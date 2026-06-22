"""
orchestrator.py — Hybrid Digital Twin Multi-Agent Orchestrator
==============================================================
REDESIGNED: Qwen2.5-0.5B handles ALL routing decisions locally.
Gemini is invoked ONLY for deep reasoning when Qwen confidence < threshold.

Architecture:
  User Query
       ↓
  Qwen Intent Router          (local, CPU-only, ≤1ms fast-path)
       ↓
  Confidence Gate             (< 0.60 → escalate to Gemini)
       ↓
  Task Classifier + Dispatcher
       ↓
  ┌────────────────────────────────────────────┐
  │ MarketplaceAgent  │ RecommendationAgent    │
  │ ReviewAgent       │ AnalyticsAgent         │
  │ ForecastAgent     │ NutritionAgent         │
  │ DiseaseAgent      │ CropAgent              │
  └────────────────────────────────────────────┘
       ↓
  Digital Twin Lightweight Update
       ↓
  Research Log (agent decision, latency, confidence)
"""
from __future__ import annotations
import logging
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)


@dataclass
class AgentResponse:
    text: str
    agent_type: str = "chat"
    products: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    error: bool = False


class AgentOrchestrator:
    GEMINI_THRESHOLD = 0.60

    def route(self, user, query: str, session=None, history=None,
              weather_context: str = "", context=None) -> AgentResponse:
        context = context or {}

        # Step 1: Qwen local intent classification (no Gemini for routing)
        from ai_engine.local_models.qwen_router import qwen_router
        routing = qwen_router.classify_intent(query)
        intent = routing["intent"]
        confidence = routing["confidence"]
        entities = routing["entities"]
        routing_method = routing["method"]
        latency_ms = routing.get("latency_ms", 0)
        needs_gemini = routing.get("needs_gemini", False)

        logger.info("Orchestrator: user=%s intent=%s conf=%.2f method=%s",
                    user.pk, intent, confidence, routing_method)

        # Step 2: Gemini only for very ambiguous queries (< ~5% of traffic)
        if needs_gemini and confidence < self.GEMINI_THRESHOLD:
            fallback = self._gemini_clarify_intent(query)
            if fallback and fallback != "general_chat":
                intent = fallback
                routing_method = "gemini"
                confidence = 0.75

        # Step 3: Merchant guard
        is_merchant = self._is_merchant(user)
        if intent in ("merchant_analytics", "merchant_forecast") and not is_merchant:
            intent = "general_chat"

        # Step 4: Dispatch to agent
        response = self._dispatch(intent, user, query, history,
                                  weather_context, context, entities, is_merchant)

        # Step 5: Digital Twin lightweight update (every request)
        try:
            from ai_engine.digital_twin.twin_engine import digital_twin_engine
            digital_twin_engine.lightweight_update(user, query, intent, entities)
        except Exception as exc:
            logger.debug("Twin update failed (non-critical): %s", exc)

        # Step 6: Research log
        try:
            from ai_engine.research.logger import ResearchLogger
            ResearchLogger.log_agent_decision(
                user_id=user.pk, query=query, intent=intent,
                agent_type=response.agent_type, confidence=confidence,
                routing_method=routing_method, latency_ms=latency_ms,
                needs_gemini=needs_gemini, entities=entities,
            )
        except Exception:
            pass

        return response

    def _dispatch(self, intent, user, query, history, weather_context,
                  context, entities, is_merchant) -> AgentResponse:
        if intent == "marketplace_search":
            from ai_engine.agents.marketplace_agent import marketplace_agent
            return marketplace_agent.handle(user, query, context)
        elif intent == "product_comparison":
            from ai_engine.agents.comparison_agent import comparison_agent
            return comparison_agent.handle(user, query, context)
        elif intent == "review_analysis":
            from ai_engine.agents.review_agent import review_agent
            return review_agent.handle(user, query, context)
        elif intent == "recommendation":
            from ai_engine.agents.recommendation_agent import recommendation_agent
            return recommendation_agent.handle(user, query, context)
        elif intent == "merchant_analytics" and is_merchant:
            from ai_engine.agents.analytics_agent import analytics_agent
            return analytics_agent.handle(user, query, context)
        elif intent == "merchant_forecast" and is_merchant:
            from ai_engine.agents.forecast_agent import forecast_agent
            return forecast_agent.handle(user, query, context)
        elif intent == "disease_query":
            from ai_engine.agents.disease_agent import disease_agent
            return disease_agent.handle(user, query, context)
        elif intent == "nutrition_query":
            from ai_engine.agents.nutrition_agent import nutrition_agent
            return nutrition_agent.handle(user, query, context)
        else:
            from ai_engine.agents.crop_agent import crop_agent
            return crop_agent.handle(user, query, history=history,
                                     weather_context=weather_context, context=context)

    def _gemini_clarify_intent(self, query: str):
        try:
            from ai_engine.services.gemini_service import gemini_service
            from ai_engine.services.prompt_manager import PromptManager
            result = gemini_service.generate_json(
                PromptManager.build_intent_prompt(query),
                system_prompt=PromptManager.INTENT_CLASSIFICATION_SYSTEM,
                temperature=0.0, agent_type="orchestrator_fallback",
            )
            return result.get("intent") if isinstance(result, dict) else None
        except Exception:
            return None

    @staticmethod
    def _is_merchant(user) -> bool:
        try:
            return hasattr(user, "account") and user.account.is_merchant
        except Exception:
            return False


orchestrator = AgentOrchestrator()
