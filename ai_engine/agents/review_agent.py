"""
review_agent.py — Review Intelligence Agent (REDESIGNED)
==========================================================
REDESIGNED: Now uses local NLP engine exclusively.
Gemini is NO LONGER used for review analysis.

Analysis pipeline (100% local):
  1. Retrieve product reviews from PostgreSQL
  2. Run ReviewNLPEngine for sentiment, aspects, complaints
  3. Compute ProductReputation score
  4. Generate explainable summary with local NLP output
  5. Persist reputation scores for research evaluation

Research contribution:
  "Cost-Efficient Local NLP for Agri-Commerce Review Intelligence"
"""
from __future__ import annotations

import logging

from ai_engine.agents.orchestrator import AgentResponse

logger = logging.getLogger(__name__)


class ReviewAgent:
    """
    Local NLP-powered review intelligence agent.
    Sentiment, aspects, complaints, and reputation scored entirely locally.
    """

    def handle(self, user, query: str, context: dict = None) -> AgentResponse:
        context = context or {}

        # Step 1: Find the product being asked about
        from ai_engine.services.product_search_service import product_search_service
        products = product_search_service.search(query=query, limit=1, user=user)

        if not products:
            return AgentResponse(
                text=(
                    "I couldn't find a product matching that query. "
                    "Please mention the product name more specifically."
                ),
                agent_type="review_agent",
            )

        product = products[0]

        # Step 2: Get reviews
        from ai_engine.services.review_service import review_service
        reviews = review_service.get_reviews_for_product(product.id)

        if not reviews:
            return AgentResponse(
                text=(
                    f"**{product.name}** has no written reviews yet.\n\n"
                    f"Overall rating: {product.rating}★ | {product.review_count} ratings\n\n"
                    "Be the first to purchase and share your experience!"
                ),
                agent_type="review_agent",
                products=[product],
            )

        # Step 3: Local NLP analysis (no Gemini)
        from ai_engine.services.review_nlp import review_nlp_engine
        reputation = review_nlp_engine.compute_product_reputation(product.id, reviews)

        # Individual review analyses for detailed output
        top_analyses = [
            review_nlp_engine.analyze_review(
                review_id=r.pk,
                text=r.comment or "",
                rating=r.rating,
                is_verified=getattr(r, "is_verified_purchase", False),
            )
            for r in reviews[:20]
        ]

        # Step 4: Build explainable response
        text = self._format_nlp_report(product, reviews, reputation, top_analyses)

        # Step 5: Persist merchant reputation
        try:
            if product.merchant:
                all_merchant_reviews = review_service.get_reviews_for_merchant(product.merchant_id)
                merchant_rep = review_nlp_engine.compute_merchant_reputation(
                    product.merchant_id, all_merchant_reviews
                )
                context["merchant_reputation"] = merchant_rep
        except Exception:
            pass

        return AgentResponse(
            text=text,
            agent_type="review_agent",
            products=[product],
            metadata={
                "reputation_score": reputation.reputation_score,
                "sentiment_distribution": reputation.sentiment_distribution,
                "top_aspects": reputation.top_aspects,
                "main_complaints": reputation.main_complaints,
                "spam_count": reputation.spam_count,
                "avg_trust_score": reputation.avg_trust_score,
                "analysis_method": "local_nlp",
                "gemini_used": False,
            },
        )

    @staticmethod
    def _format_nlp_report(product, reviews, reputation, analyses) -> str:
        total = reputation.total_reviews
        helpful = reputation.helpful_review_count
        spam = reputation.spam_count
        rep_score = reputation.reputation_score
        sentiment = reputation.sentiment_distribution

        positive_pct = round(
            sentiment.get("positive", 0) / max(total - spam, 1) * 100
        )

        lines = [
            f"## 📊 Review Intelligence Report: {product.name}\n",
            f"**Reputation Score:** {rep_score}/100 | "
            f"**Rating:** {product.rating}★ | "
            f"**Reviews:** {total} total ({helpful} detailed, {spam} filtered)\n",

            f"**Sentiment:** {positive_pct}% positive | "
            f"**Trust Score:** {round(reputation.avg_trust_score * 100)}%\n",
        ]

        # Aspect breakdown
        if reputation.top_aspects:
            lines.append("### 🔍 Aspect Analysis")
            aspect_icons = {
                "quality": "⚗️", "price": "💰", "delivery": "🚚",
                "freshness": "🌿", "quantity": "📦", "customer_service": "🤝"
            }
            for aspect, sent in reputation.top_aspects.items():
                icon = aspect_icons.get(aspect, "•")
                emoji = "✅" if sent == "positive" else "❌" if sent == "negative" else "➖"
                lines.append(f"{icon} **{aspect.replace('_', ' ').title()}:** {emoji} {sent.title()}")
            lines.append("")

        # Sentiment distribution
        pos = sentiment.get("positive", 0)
        neg = sentiment.get("negative", 0)
        neu = sentiment.get("neutral", 0)
        lines.extend([
            "### 💬 Sentiment Breakdown",
            f"✅ Positive: {pos} reviews | ❌ Negative: {neg} | ➖ Neutral: {neu}\n",
        ])

        # Main complaints
        if reputation.main_complaints:
            lines.append("### ⚠️ Reported Issues")
            complaint_labels = {
                "expired_product": "Expired/stale product",
                "wrong_product": "Wrong item delivered",
                "fake_product": "Authenticity concern",
                "delivery_issue": "Delivery problem",
                "price_complaint": "Overpriced",
                "quality_complaint": "Does not work as expected",
            }
            for c in reputation.main_complaints:
                lines.append(f"- {complaint_labels.get(c, c.replace('_', ' ').title())}")
            lines.append("")

        # Highlight snippets
        if reputation.summary_snippets:
            lines.append("### 💡 Representative Reviews")
            for snippet in reputation.summary_snippets[:2]:
                lines.append(f"> _{snippet}_\n")

        # Verdict
        lines.append("### 🏁 Verdict")
        if rep_score >= 75:
            verdict = f"✅ **Highly Recommended** — Strong reputation with {positive_pct}% positive feedback."
        elif rep_score >= 55:
            verdict = f"👍 **Generally Positive** — Good product with some minor issues noted."
        elif rep_score >= 35:
            verdict = f"⚠️ **Mixed Reviews** — Consider the complaints before purchasing."
        else:
            verdict = f"❌ **Caution Advised** — Significant issues reported by customers."

        lines.append(verdict)
        lines.append(f"\n_Analysis by local NLP engine across {total} reviews. "
                     f"{spam} spam/low-quality reviews filtered out._")

        return "\n".join(lines)


review_agent = ReviewAgent()
