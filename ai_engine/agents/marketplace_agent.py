"""
marketplace_agent.py — Digital Twin-Aware Product Search Agent (REDESIGNED)
=============================================================================
REDESIGNED: Integrates Digital Twin profile into search results.

Changes from v1:
  - Query is rewritten by Qwen local model before PostgreSQL search
  - Search results are ranked using Digital Twin profile
  - Gemini still used for natural-language narration (DB data only, no hallucination)
  - Trust score applied to result ordering
  - Research logging for every search event
"""
from __future__ import annotations

import json
import logging

from ai_engine.agents.orchestrator import AgentResponse

logger = logging.getLogger(__name__)


class MarketplaceAgent:
    """
    Twin-aware product search agent.
    Retrieval: PostgreSQL (FTS + trigram).
    Ranking: Digital Twin preference matching.
    Narration: Gemini (data-grounded, no hallucination).
    """

    def handle(self, user, query: str, context: dict = None) -> AgentResponse:
        context = context or {}

        # Step 1: Qwen query rewriting (improve recall, local only)
        from ai_engine.local_models.qwen_router import qwen_router
        rewritten_query = qwen_router.rewrite_query(query)
        if rewritten_query and rewritten_query.lower() != query.lower():
            logger.debug("MarketplaceAgent: rewritten '%s' → '%s'", query, rewritten_query)

        # Step 2: Get Digital Twin for preference-aware search
        twin_profile = {}
        try:
            from ai_engine.digital_twin.twin_engine import digital_twin_engine
            twin_profile = digital_twin_engine.get_profile(user, rebuild_if_stale=False)
        except Exception:
            pass

        # Step 3: PostgreSQL retrieval with twin-aware ranking
        from ai_engine.recommendation.hybrid_engine import pg_retriever, hybrid_engine
        candidates = pg_retriever.retrieve(
            query=rewritten_query or query,
            twin_profile=twin_profile,
            user=user,
            limit=15,
        )

        if not candidates:
            return AgentResponse(
                text=(
                    "I searched our marketplace but couldn't find matching products. "
                    "Try different keywords, or browse the full marketplace."
                ),
                agent_type="marketplace_agent",
                products=[],
                metadata={"query": query, "rewritten": rewritten_query, "result_count": 0},
            )

        # Step 4: Light twin-aware ranking (only if profile exists)
        if twin_profile and len(candidates) > 3:
            scored = hybrid_engine.rank(
                candidates=candidates,
                user=user,
                twin_profile=twin_profile,
                top_k=6,
            )
            products = [sp.product for sp in scored]
            ranking_applied = True
        else:
            products = candidates[:6]
            ranking_applied = False

        # Step 5: Gemini narrates (only has real DB data — no hallucination possible)
        from ai_engine.services.gemini_service import gemini_service
        from ai_engine.services.prompt_manager import PromptManager

        products_json = json.dumps(
            [self._serialize(p) for p in products], indent=2, ensure_ascii=False
        )
        prompt = PromptManager.build_product_search_prompt(query, products_json)
        text = gemini_service.generate(
            prompt=prompt,
            system_prompt=PromptManager.PRODUCT_SEARCH_SYSTEM,
            temperature=0.3,
            agent_type="marketplace_agent",
        )

        if not text:
            text = (
                f"Found **{len(products)} products** matching "
                f"**\"{query}\"**. See the product cards below."
            )

        # Step 6: Log interaction for research
        try:
            from ai_engine.research.logger import ResearchLogger
            for p in products[:4]:
                ResearchLogger.log_recommendation_interaction(
                    user_id=user.pk, product_id=p.pk, action="viewed"
                )
        except Exception:
            pass

        return AgentResponse(
            text=text,
            agent_type="marketplace_agent",
            products=products,
            metadata={
                "query": query,
                "rewritten_query": rewritten_query,
                "result_count": len(products),
                "twin_ranking_applied": ranking_applied,
            },
        )

    @staticmethod
    def _serialize(product) -> dict:
        return {
            "id": product.pk,
            "name": product.name,
            "price_bdt": float(product.price),
            "category": product.category.name,
            "merchant": (
                product.merchant.merchant_profile.shop_name
                if product.merchant and hasattr(product.merchant, "merchant_profile")
                else "AgroSense"
            ),
            "rating": float(product.rating),
            "review_count": product.review_count,
            "in_stock": product.in_stock,
            "stock": product.stock,
            "badge": product.badge,
            "unit": product.unit,
        }


marketplace_agent = MarketplaceAgent()
