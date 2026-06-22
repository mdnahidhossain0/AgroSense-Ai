"""
comparison_agent.py — Product Comparison Agent (REDESIGNED)
=============================================================
REDESIGNED: Product name extraction uses Qwen local model first.
Gemini still used for final comparison reasoning (domain knowledge needed).
All scoring uses local hybrid engine — Gemini only writes narrative.
"""
from __future__ import annotations
import json
import re
from ai_engine.agents.orchestrator import AgentResponse
from ai_engine.services.gemini_service import gemini_service
from ai_engine.services.product_search_service import product_search_service
from ai_engine.services.comparison_service import comparison_service
from ai_engine.services.prompt_manager import PromptManager


class ComparisonAgent:
    """
    Product comparison with local scoring + Gemini narrative.
    Local: price/rating/stock/review scoring (no API cost)
    Gemini: agronomic comparison reasoning (domain value)
    """

    def handle(self, user, query: str, context: dict = None) -> AgentResponse:
        # Step 1: Extract product names — try Qwen regex first, Gemini as fallback
        product_names = self._extract_names_local(query)
        if len(product_names) < 2:
            product_names = self._extract_names_gemini(query)

        # Step 2: Retrieve products from PostgreSQL
        if len(product_names) >= 2:
            products = []
            for name in product_names[:2]:
                matches = product_search_service.search(query=name, limit=1, user=user)
                if matches:
                    products.append(matches[0])
        else:
            products = product_search_service.search(query=query, limit=2, user=user)

        if len(products) < 2:
            return AgentResponse(
                text=(
                    "I need at least two products to compare. "
                    "Try: *'Compare Tricyclazole fungicide and Carbendazim fungicide'*"
                ),
                agent_type="comparison_agent",
                products=products,
            )

        # Step 3: Local scoring (hybrid engine scores — no Gemini needed)
        twin_profile = {}
        try:
            from ai_engine.digital_twin.twin_engine import digital_twin_engine
            twin_profile = digital_twin_engine.get_profile(user, rebuild_if_stale=False)
        except Exception:
            pass

        from ai_engine.recommendation.hybrid_engine import hybrid_engine
        scored = hybrid_engine.rank(
            candidates=products, user=user, twin_profile=twin_profile, top_k=2
        )

        # Step 4: Enrich with review data
        product_a_data = comparison_service.enrich_product(products[0])
        product_b_data = comparison_service.enrich_product(products[1])

        # Attach local hybrid scores
        if len(scored) >= 2:
            product_a_data["hybrid_score"] = round(scored[0].trust_adjusted_score * 100, 1)
            product_b_data["hybrid_score"] = round(scored[1].trust_adjusted_score * 100, 1)
            product_a_data["reasoning_chain"] = scored[0].reasoning_chain[:3]
            product_b_data["reasoning_chain"] = scored[1].reasoning_chain[:3]

        # Step 5: Gemini writes agronomic comparison narrative (domain expertise)
        prompt = PromptManager.build_comparison_prompt(product_a_data, product_b_data)
        comparison_json = gemini_service.generate_json(
            prompt=prompt,
            system_prompt=PromptManager.COMPARISON_SYSTEM,
            temperature=0.2,
            agent_type="comparison_agent",
        )

        if comparison_json and isinstance(comparison_json, dict):
            text = self._format_comparison(
                comparison_json, products[0].name, products[1].name,
                product_a_data, product_b_data
            )
        else:
            text = self._fallback_comparison(product_a_data, product_b_data)

        return AgentResponse(
            text=text,
            agent_type="comparison_agent",
            products=products,
            metadata={
                "comparison": comparison_json or {},
                "hybrid_scores": {
                    products[0].name: product_a_data.get("hybrid_score", 0),
                    products[1].name: product_b_data.get("hybrid_score", 0),
                },
                "gemini_used": True,
                "local_scoring": True,
            },
        )

    @staticmethod
    def _extract_names_local(query: str) -> list[str]:
        """
        Regex-based local product name extraction.
        Handles patterns: "compare X and Y", "X vs Y", "X or Y".
        """
        patterns = [
            r"compare\s+(.+?)\s+(?:and|vs\.?|versus|with)\s+(.+?)(?:\?|$)",
            r"(.+?)\s+(?:vs\.?|versus)\s+(.+?)(?:\?|$)",
            r"(.+?)\s+or\s+(.+?)\s+(?:which|what|better|best)(?:\?|$)",
            r"difference between\s+(.+?)\s+and\s+(.+?)(?:\?|$)",
            r"(.+?)\s+compared to\s+(.+?)(?:\?|$)",
        ]
        q = query.strip().lower()
        for pattern in patterns:
            m = re.search(pattern, q, re.IGNORECASE)
            if m:
                a = m.group(1).strip().rstrip(" ,.")
                b = m.group(2).strip().rstrip(" ,.")
                if len(a) > 2 and len(b) > 2:
                    return [a, b]
        return []

    @staticmethod
    def _extract_names_gemini(query: str) -> list[str]:
        """Gemini fallback for complex product name extraction."""
        try:
            prompt = (
                f'Extract the two product names being compared. '
                f'Return ONLY JSON: {{"product_a": "name", "product_b": "name"}} '
                f'Query: "{query}"'
            )
            result = gemini_service.generate_json(
                prompt, temperature=0.0, agent_type="comparison_agent"
            )
            if isinstance(result, dict):
                names = [result.get("product_a"), result.get("product_b")]
                return [n for n in names if n]
        except Exception:
            pass
        return []

    @staticmethod
    def _format_comparison(data: dict, name_a: str, name_b: str,
                           data_a: dict, data_b: dict) -> str:
        winner = data.get("winner", "Tie")
        reasoning = data.get("reasoning", "")
        a = data.get("product_a", {})
        b = data.get("product_b", {})

        score_a = data_a.get("hybrid_score", "–")
        score_b = data_b.get("hybrid_score", "–")

        lines = [
            f"## 🔍 Comparison: {name_a} vs {name_b}\n",
            f"### {name_a} — Hybrid Match Score: {score_a}/100",
            f"**Pros:** {', '.join(a.get('pros', [])[:3])}",
            f"**Cons:** {', '.join(a.get('cons', [])[:2])}",
            f"Value: {a.get('value_score', '–')}/10 | "
            f"Performance: {a.get('performance_score', '–')}/10 | "
            f"Popularity: {a.get('popularity_score', '–')}/10\n",

            f"### {name_b} — Hybrid Match Score: {score_b}/100",
            f"**Pros:** {', '.join(b.get('pros', [])[:3])}",
            f"**Cons:** {', '.join(b.get('cons', [])[:2])}",
            f"Value: {b.get('value_score', '–')}/10 | "
            f"Performance: {b.get('performance_score', '–')}/10 | "
            f"Popularity: {b.get('popularity_score', '–')}/10\n",

            f"### 🏆 Winner: {winner}",
            reasoning,
        ]

        best_for = data.get("best_for", {})
        if best_for:
            lines += [
                f"\n**Best for {name_a}:** {best_for.get('product_a', '')}",
                f"**Best for {name_b}:** {best_for.get('product_b', '')}",
            ]

        lines.append("\n_Scored using local Hybrid Engine (preference + quality + popularity + seasonal)._")
        return "\n".join(lines)

    @staticmethod
    def _fallback_comparison(a: dict, b: dict) -> str:
        winner = a["name"] if float(a.get("rating", 0)) >= float(b.get("rating", 0)) else b["name"]
        return (
            f"**{a['name']}** — ৳{a['price']} | {a.get('rating', '–')}★ | "
            f"Hybrid Score: {a.get('hybrid_score', '–')}/100\n\n"
            f"**{b['name']}** — ৳{b['price']} | {b.get('rating', '–')}★ | "
            f"Hybrid Score: {b.get('hybrid_score', '–')}/100\n\n"
            f"Based on rating and hybrid profile score: **{winner}** is the stronger choice."
        )


comparison_agent = ComparisonAgent()
