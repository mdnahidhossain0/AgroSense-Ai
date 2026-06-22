"""
ai_engine/agents/recommendation_agent.py (REDESIGNED)
=======================================================
Hybrid Recommendation Agent — No Gemini Required

Full pipeline:
  1. PostgreSQL candidate retrieval (FTS + trigram + category + crop + collaborative)
  2. Digital Twin 5-profile scoring
  3. Hybrid engine ranking (5-component weighted scoring)
  4. Explainable AI output (reasoning chain per product)
  5. Trust-adjusted final scores
  6. Research logging for evaluation

Gemini NOT used here. All recommendation intelligence is local.
Gemini is only used by crop/disease/nutrition agents for domain expertise.
"""
from __future__ import annotations

import logging
from ai_engine.agents.orchestrator import AgentResponse

logger = logging.getLogger(__name__)


class RecommendationAgent:
    """
    Explainable, Trust-Aware, Hybrid Recommendation Agent.

    Research contributions implemented here:
      1. Hybrid Recommendation (content + collaborative + popularity + behavioral + seasonal)
      2. Explainable AI (reasoning chain for every recommendation)
      3. Trust-Aware scoring (trust profile from Digital Twin)
      4. PostgreSQL-only retrieval (no vector DB)
      5. Digital Twin multi-profile matching
    """

    def handle(self, user, query: str, context: dict = None) -> AgentResponse:
        context = context or {}

        # Step 1: Get Digital Twin profile (all 5 profiles)
        twin_profile = self._get_twin_profile(user)

        # Step 2: PostgreSQL candidate retrieval
        from ai_engine.recommendation.hybrid_engine import pg_retriever
        candidates = pg_retriever.retrieve(
            query=query,
            twin_profile=twin_profile,
            user=user,
            limit=20,
        )

        if not candidates:
            return AgentResponse(
                text=(
                    "I couldn't find products matching your profile yet. "
                    "As you explore and purchase, your recommendations will become "
                    "increasingly personalized. Browse our marketplace to get started!"
                ),
                agent_type="recommendation_agent",
                metadata={"personalized": False, "candidate_count": 0},
            )

        # Step 3: Hybrid engine ranking with explainability
        from ai_engine.recommendation.hybrid_engine import hybrid_engine
        scored_products = hybrid_engine.rank(
            candidates=candidates,
            user=user,
            twin_profile=twin_profile,
            top_k=6,
        )

        # Step 4: Log multi-agent context (disease/nutrition agent → recommendation)
        self._log_cross_agent_context(user, context)

        # Step 5: Build explainable response text
        response_text = self._build_explainable_response(
            scored_products=scored_products,
            twin_profile=twin_profile,
            query=query,
        )

        # Step 6: Return with full metadata for research evaluation
        top_products = [sp.product for sp in scored_products[:4]]
        metadata = {
            "personalized": bool(twin_profile.get("marketplace", {}).get("total_orders", 0) > 0),
            "candidate_count": len(candidates),
            "scored_count": len(scored_products),
            "trust_profile": twin_profile.get("trust", {}),
            "recommendation_scores": [sp.to_dict() for sp in scored_products[:4]],
            "routing_method": "hybrid_local",
            "gemini_used": False,
        }

        return AgentResponse(
            text=response_text,
            agent_type="recommendation_agent",
            products=top_products,
            metadata=metadata,
        )

    @staticmethod
    def _get_twin_profile(user) -> dict:
        """Get Digital Twin with all 5 profiles. Rebuild if stale."""
        try:
            from ai_engine.digital_twin.twin_engine import digital_twin_engine
            return digital_twin_engine.get_profile(user, rebuild_if_stale=True)
        except Exception as exc:
            logger.warning("RecommendationAgent: twin profile error: %s", exc)
            return {}

    @staticmethod
    def _build_explainable_response(scored_products, twin_profile, query) -> str:
        """
        Build the explainable recommendation response.
        Every product MUST include its reasoning chain and trust-adjusted score.
        """
        mp = twin_profile.get("marketplace", {})
        health = twin_profile.get("health", {})
        agri = twin_profile.get("agriculture", {})

        # Personalization summary
        summary_parts = []
        if mp.get("top_categories"):
            cats = ", ".join(mp["top_categories"][:3])
            summary_parts.append(f"your interest in {cats}")
        if agri.get("crops_grown"):
            crops = ", ".join(agri["crops_grown"][:2])
            summary_parts.append(f"your {crops} farming")
        if health.get("health_conditions"):
            conditions = ", ".join(health["health_conditions"][:2])
            summary_parts.append(f"your {conditions} dietary needs")

        if summary_parts:
            summary = f"*Personalized based on {', '.join(summary_parts)}.*"
        else:
            summary = "*Based on top-rated products and seasonal demand.*"

        lines = [f"## 🌱 Smart Recommendations\n", summary, ""]

        for i, sp in enumerate(scored_products[:4], 1):
            p = sp.product
            price_str = f"৳{p.price}"
            if p.original_price and p.original_price > p.price:
                price_str += f" ~~৳{p.original_price}~~ ({p.discount_pct}% off)"

            # Score display
            score_pct = round(sp.trust_adjusted_score * 100)
            confidence_pct = round(sp.confidence * 100)

            lines.extend([
                f"### {i}. {p.name}",
                f"**{price_str}** | {p.category.name} | {p.rating}★ ({p.review_count} reviews)",
                f"**Match Score:** {score_pct}% | **Confidence:** {confidence_pct}%",
                "",
                "**Why this recommendation:**",
            ])

            # Reasoning chain (explainable AI)
            for reason in sp.reasoning_chain[:5]:
                lines.append(f"- {reason}")

            # Component score breakdown (for transparency)
            components = sp.to_dict()["component_scores"]
            breakdown = (
                f"*Score breakdown: Preference {round(components['user_preference']*100)}% | "
                f"Community {round(components['behavioral_similarity']*100)}% | "
                f"Quality {round(components['product_quality']*100)}% | "
                f"Seasonal {round(components['seasonal_relevance']*100)}%*"
            )
            lines.append(breakdown)
            lines.append("")

        # Trust explanation footer
        trust = twin_profile.get("trust", {})
        tier = trust.get("trust_tier", "developing")
        if tier == "high":
            lines.append("🔒 *High confidence — based on your established purchase patterns.*")
        elif tier == "established":
            lines.append("📊 *Recommendations calibrated to your purchase history.*")
        else:
            lines.append("💡 *Recommendations improve with each interaction and purchase.*")

        return "\n".join(lines)

    @staticmethod
    def _log_cross_agent_context(user, context: dict) -> None:
        """Log cross-agent context (when disease/nutrition agent passes context here)."""
        source_agent = context.get("source_agent")
        if source_agent:
            try:
                from ai_engine.research.logger import ResearchLogger
                ResearchLogger.log_agent_communication(
                    from_agent=source_agent,
                    to_agent="recommendation_agent",
                    message_type="context_enrichment",
                    payload_summary={
                        "disease": context.get("disease"),
                        "nutrition_goal": context.get("nutrition_goal"),
                    },
                    user_id=user.pk,
                )
            except Exception:
                pass


recommendation_agent = RecommendationAgent()
