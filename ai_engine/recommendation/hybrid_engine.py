"""
ai_engine/recommendation/hybrid_engine.py
==========================================
Hybrid Recommendation Engine — No LLM Required

Implements 5-component hybrid scoring:

  Final Score = 0.30 × UserPreferenceMatch
              + 0.25 × BehavioralSimilarity
              + 0.20 × ProductQuality
              + 0.15 × MarketplacePopularity
              + 0.10 × SeasonalRelevance

Components:
  1. Content-Based Filtering    — product features vs. user profile
  2. Collaborative Filtering    — what similar users bought
  3. Popularity Scoring         — sales rank, review count, rating
  4. Behavioral Scoring         — Digital Twin affinity signals
  5. Digital Twin Matching      — multi-profile feature alignment

Every recommendation includes:
  - Final composite score
  - Per-component breakdown
  - Reasoning chain (explainable AI)
  - Confidence score
  - Alternative products
  - Trust-adjusted score

Research contribution:
  "Explainable Recommendation Framework with Trust-Aware Scoring"
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Optional

from django.utils import timezone

logger = logging.getLogger(__name__)

# ── Score weights (from research design) ──────────────────────────────────────
WEIGHT_USER_PREFERENCE = 0.30
WEIGHT_BEHAVIORAL_SIM  = 0.25
WEIGHT_PRODUCT_QUALITY = 0.20
WEIGHT_POPULARITY      = 0.15
WEIGHT_SEASONAL        = 0.10

# ── Seasonal demand signals for Bangladesh ────────────────────────────────────
BD_SEASONAL_SIGNALS: dict[int, dict] = {
    1:  {"high": ["wheat", "mustard", "potato", "fertilizer"], "low": ["rice seed"]},
    2:  {"high": ["fungicide", "insecticide", "harvest tool"], "low": []},
    3:  {"high": ["paddy seed", "irrigation", "fertilizer"], "low": ["potato"]},
    4:  {"high": ["rice seed", "pesticide", "drip irrigation"], "low": []},
    5:  {"high": ["urea", "potash", "fungicide", "spray pump"], "low": []},
    6:  {"high": ["fungicide", "flood-resistant seed", "drainage"], "low": []},
    7:  {"high": ["blast control", "organic fertilizer"], "low": []},
    8:  {"high": ["pesticide", "blight control", "soil amendment"], "low": []},
    9:  {"high": ["harvest equipment", "post-harvest treatment"], "low": []},
    10: {"high": ["vegetable seed", "compost", "npk fertilizer"], "low": []},
    11: {"high": ["wheat seed", "onion seed", "garlic seed", "urea"], "low": []},
    12: {"high": ["potato", "cold-season vegetable", "fungicide"], "low": []},
}


# ── Scored product container ───────────────────────────────────────────────────

@dataclass
class ScoredProduct:
    """A product with full scoring breakdown and reasoning chain."""
    product: object                     # Django Product ORM object
    final_score: float = 0.0
    confidence: float = 0.0
    trust_adjusted_score: float = 0.0

    # Component scores (0–1 each)
    user_preference_score: float = 0.0
    behavioral_similarity: float = 0.0
    product_quality_score: float = 0.0
    popularity_score: float = 0.0
    seasonal_score: float = 0.0

    # Explainability
    reasoning_chain: list[str] = field(default_factory=list)
    matched_signals: list[str] = field(default_factory=list)
    alternative_product_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "product_id": self.product.pk,
            "product_name": self.product.name,
            "final_score": round(self.final_score, 4),
            "confidence": round(self.confidence, 4),
            "trust_adjusted_score": round(self.trust_adjusted_score, 4),
            "component_scores": {
                "user_preference": round(self.user_preference_score, 4),
                "behavioral_similarity": round(self.behavioral_similarity, 4),
                "product_quality": round(self.product_quality_score, 4),
                "popularity": round(self.popularity_score, 4),
                "seasonal_relevance": round(self.seasonal_score, 4),
            },
            "reasoning_chain": self.reasoning_chain,
            "matched_signals": self.matched_signals,
            "alternative_product_ids": self.alternative_product_ids,
        }


# ── Component scorers ──────────────────────────────────────────────────────────

class UserPreferenceScorer:
    """
    Content-based filtering: product features vs. user Digital Twin profiles.
    Combines health, agriculture, and marketplace profile signals.
    """

    def score(self, product, twin_profile: dict) -> tuple[float, list[str]]:
        """
        Returns (score 0–1, list of matched signals).
        """
        score = 0.0
        signals: list[str] = []

        p_name = product.name.lower()
        p_desc = (product.description or "").lower()
        p_cat = product.category.name.lower() if product.category else ""
        p_text = f"{p_name} {p_desc} {p_cat}"

        # ── Marketplace profile match ─────────────────────────────────────────
        mp = twin_profile.get("marketplace", {})
        cat_affinities = mp.get("category_affinity_scores", {})
        for cat, affinity in cat_affinities.items():
            if cat.lower() in p_cat:
                score += min(affinity * 0.3, 0.3)
                signals.append(f"Matches preferred category: {cat}")
                break

        # Budget alignment
        budget = mp.get("budget_range", "unknown")
        price = float(product.price)
        if budget == "low" and price <= 500:
            score += 0.15
            signals.append("Price fits your budget range")
        elif budget == "medium" and price <= 2000:
            score += 0.12
            signals.append("Price fits your budget range")
        elif budget == "high":
            score += 0.08  # premium buyers score any price

        # ── Agriculture profile match ─────────────────────────────────────────
        agri = twin_profile.get("agriculture", {})
        crops = agri.get("crops_grown", [])
        for crop in crops:
            if crop.lower() in p_text:
                score += 0.20
                signals.append(f"Relevant to your crop: {crop}")
                break

        # Disease vulnerability match
        vuln = agri.get("disease_vulnerability", {})
        if "fungal" in vuln and any(w in p_text for w in ["fungicide", "fungal"]):
            score += 0.15
            signals.append("Addresses your fungal disease risk")
        if "pest" in vuln and any(w in p_text for w in ["pesticide", "insecticide", "pest"]):
            score += 0.15
            signals.append("Addresses your pest control needs")

        # Farming style match
        style = agri.get("farming_style", "")
        if style == "organic" and "organic" in p_text:
            score += 0.12
            signals.append("Matches your organic farming preference")
        elif style == "intensive" and any(w in p_text for w in ["urea", "dap", "chemical"]):
            score += 0.10
            signals.append("Matches your intensive farming inputs")

        # ── Health profile match ──────────────────────────────────────────────
        health = twin_profile.get("health", {})
        conditions = health.get("health_conditions", [])
        if "diabetes" in conditions and any(
            w in p_text for w in ["brown rice", "oats", "bitter gourd", "low sugar"]
        ):
            score += 0.18
            signals.append("Suitable for diabetic dietary profile")
        if "high_protein" in conditions and any(
            w in p_text for w in ["lentil", "soybean", "chickpea", "protein"]
        ):
            score += 0.15
            signals.append("High protein content matches your nutrition goal")

        # Organic preference
        if health.get("organic_preference_score", 0) > 0.5 and "organic" in p_text:
            score += 0.10
            signals.append("Matches your organic food preference")

        return min(score, 1.0), signals


class BehavioralSimilarityScorer:
    """
    Collaborative filtering: compares current user's behavior to
    users with similar purchase patterns.
    Uses purchase co-occurrence matrix derived from orders table.
    """

    def score(self, product, user, twin_profile: dict) -> tuple[float, list[str]]:
        """
        Returns (behavioral similarity score 0–1, signals).
        """
        signals: list[str] = []
        score = 0.0

        try:
            # Find users who bought the same category products
            similar_users_data = self._find_similar_purchasers(product, user)

            if similar_users_data["co_purchaser_count"] > 0:
                # Normalize: more co-purchasers = higher score
                score += min(similar_users_data["co_purchaser_count"] / 50, 0.5)
                signals.append(
                    f"{similar_users_data['co_purchaser_count']} similar users purchased this"
                )

            # Wishlist signal: others with similar profiles wishlisted this
            if similar_users_data["wishlist_count"] > 0:
                score += min(similar_users_data["wishlist_count"] / 30, 0.3)
                signals.append(
                    f"{similar_users_data['wishlist_count']} users in your segment wishlisted this"
                )

            # Recent trend: spike in purchases in last 7 days
            if similar_users_data["recent_purchases"] > 5:
                score += 0.20
                signals.append("Trending product among similar users this week")

        except Exception as exc:
            logger.debug("BehavioralSimilarityScorer error: %s", exc)

        return min(score, 1.0), signals

    @staticmethod
    def _find_similar_purchasers(product, current_user) -> dict:
        """
        Find users who bought from the same category (collaborative signal).
        Lightweight co-occurrence without full matrix factorization.
        """
        try:
            from orders.models import OrderItem
            from django.utils import timezone

            cutoff_30d = timezone.now() - timedelta(days=30)
            cutoff_7d = timezone.now() - timedelta(days=7)

            # How many OTHER users bought this product
            co_purchasers = (
                OrderItem.objects
                .filter(product=product)
                .exclude(order__customer=current_user)
                .values("order__customer")
                .distinct()
                .count()
            )

            # Wishlist signals
            wishlist_count = 0
            try:
                from marketplace.models import WishlistItem
                wishlist_count = (
                    WishlistItem.objects
                    .filter(product=product)
                    .exclude(wishlist__user=current_user)
                    .count()
                )
            except Exception:
                pass

            # Recent purchase velocity
            recent = (
                OrderItem.objects
                .filter(product=product, order__created_at__gte=cutoff_7d)
                .count()
            )

            return {
                "co_purchaser_count": co_purchasers,
                "wishlist_count": wishlist_count,
                "recent_purchases": recent,
            }
        except Exception:
            return {"co_purchaser_count": 0, "wishlist_count": 0, "recent_purchases": 0}


class ProductQualityScorer:
    """
    Product quality score based on rating, verified reviews,
    review volume, and merchant reputation.
    """

    def score(self, product) -> tuple[float, list[str]]:
        """Returns (quality score 0–1, signals)."""
        signals: list[str] = []
        score = 0.0

        # Rating component (40% of quality score)
        rating = float(product.rating)
        rating_norm = (rating - 1.0) / 4.0  # 1→0, 5→1
        score += 0.40 * rating_norm
        if rating >= 4.5:
            signals.append(f"Excellent rating: {rating}★")
        elif rating >= 4.0:
            signals.append(f"Strong rating: {rating}★")

        # Review volume component (30% of quality score)
        review_count = product.review_count
        review_norm = min(review_count / 100, 1.0)  # capped at 100 reviews
        score += 0.30 * review_norm
        if review_count >= 50:
            signals.append(f"Highly reviewed: {review_count} reviews")
        elif review_count >= 10:
            signals.append(f"Well-reviewed: {review_count} reviews")

        # Stock availability (15%)
        stock = product.stock
        if stock > 50:
            score += 0.15
            signals.append("Well-stocked")
        elif stock > 10:
            score += 0.10
        elif stock > 0:
            score += 0.05
            signals.append(f"Limited stock: {stock} remaining")

        # Merchant verification (15%)
        try:
            if product.merchant and product.merchant.merchant_profile.is_verified:
                score += 0.15
                signals.append("Verified merchant")
            else:
                score += 0.05
        except Exception:
            score += 0.05

        return min(score, 1.0), signals


class PopularityScorer:
    """
    Marketplace popularity based on sales velocity, trending signals,
    and category popularity rank.
    """

    def score(self, product) -> tuple[float, list[str]]:
        """Returns (popularity score 0–1, signals)."""
        signals: list[str] = []
        score = 0.0

        try:
            from orders.models import OrderItem
            cutoff_30d = timezone.now() - timedelta(days=30)

            # Sales in last 30 days
            recent_sales = OrderItem.objects.filter(
                product=product,
                order__created_at__gte=cutoff_30d,
            ).count()
            sales_norm = min(recent_sales / 100, 0.50)
            score += sales_norm
            if recent_sales > 20:
                signals.append(f"Popular: {recent_sales} units sold this month")
            elif recent_sales > 5:
                signals.append(f"Selling well: {recent_sales} units this month")

            # Badge bonus
            badge = product.badge or ""
            badge_scores = {"Popular": 0.25, "New": 0.15, "Sale": 0.20,
                           "Organic": 0.15, "Premium": 0.15}
            if badge in badge_scores:
                score += badge_scores[badge]
                signals.append(f"Badge: {badge}")

            # Review count as proxy for lifetime popularity
            review_norm = min(product.review_count / 200, 0.25)
            score += review_norm

        except Exception as exc:
            logger.debug("PopularityScorer error: %s", exc)
            # Fallback: use review count only
            score = min(product.review_count / 200, 0.5)

        return min(score, 1.0), signals


class SeasonalRelevanceScorer:
    """
    Scores product relevance for the current Bangladesh agricultural season.
    """

    def score(self, product) -> tuple[float, list[str]]:
        """Returns (seasonal score 0–1, signals)."""
        signals: list[str] = []
        score = 0.0

        month = timezone.now().month
        seasonal = BD_SEASONAL_SIGNALS.get(month, {"high": [], "low": []})

        p_text = f"{product.name} {product.description or ''}".lower()

        high_demand = seasonal.get("high", [])
        low_demand = seasonal.get("low", [])

        # High seasonal demand
        for item in high_demand:
            if item.lower() in p_text:
                score = 0.90
                signals.append(f"High seasonal demand in current season")
                break

        # Moderate match (category alignment)
        if score == 0.0:
            cat = product.category.name.lower() if product.category else ""
            if any(h.lower() in cat for h in high_demand):
                score = 0.60
                signals.append("Category aligns with seasonal demand")

        # Off-season penalty
        for item in low_demand:
            if item.lower() in p_text:
                score = max(score - 0.30, 0.10)
                break

        # Default neutral score
        if score == 0.0:
            score = 0.40  # neutral baseline

        return score, signals


# ── Trust engine integration ───────────────────────────────────────────────────

class TrustAdjuster:
    """
    Applies trust score to adjust recommendation confidence.

    Trust Score = ProfileMatch × HistoricalSuccess × ProductReputation
                × ReviewSentiment × RecommendationConfidence

    Higher trust → recommendations shown with more confidence.
    Lower trust → recommendations include uncertainty caveats.
    """

    def adjust(
        self,
        base_score: float,
        trust_profile: dict,
        product_reputation: float,
        review_sentiment: float,
    ) -> tuple[float, float, str]:
        """
        Returns (trust_adjusted_score, trust_score, trust_explanation).
        """
        # Component factors
        profile_match = min(base_score + 0.1, 1.0)  # base score as proxy
        historical_success = trust_profile.get("conversion_rate", 0.5)
        reputation = product_reputation
        sentiment = review_sentiment
        rec_confidence = base_score

        # Weighted trust score
        trust_score = (
            0.25 * profile_match
            + 0.25 * historical_success
            + 0.20 * reputation
            + 0.15 * sentiment
            + 0.15 * rec_confidence
        )
        trust_score = round(min(trust_score, 1.0), 4)

        # Adjust base score with trust dampening
        trust_adjusted = round(base_score * (0.7 + 0.3 * trust_score), 4)

        # Trust explanation
        tier = trust_profile.get("trust_tier", "developing")
        if tier == "high":
            explanation = "High confidence — matches your established preferences"
        elif tier == "established":
            explanation = "Good match based on your purchase history"
        elif tier == "developing":
            explanation = "Suggested based on general profile — confidence will improve with use"
        else:
            explanation = "New user recommendation — browse to personalize further"

        return trust_adjusted, trust_score, explanation


# ── Main Hybrid Engine ─────────────────────────────────────────────────────────

class HybridRecommendationEngine:
    """
    Main hybrid recommendation engine.

    Workflow:
      1. PostgreSQL candidate retrieval (no vector DB)
      2. Score each candidate with 5 components
      3. Compute weighted final score
      4. Apply trust adjustment
      5. Build reasoning chain
      6. Return ranked ScoredProducts with full explainability
    """

    def __init__(self):
        self.user_pref_scorer = UserPreferenceScorer()
        self.behavioral_scorer = BehavioralSimilarityScorer()
        self.quality_scorer = ProductQualityScorer()
        self.popularity_scorer = PopularityScorer()
        self.seasonal_scorer = SeasonalRelevanceScorer()
        self.trust_adjuster = TrustAdjuster()

    def rank(
        self,
        candidates: list,
        user,
        twin_profile: dict,
        top_k: int = 6,
    ) -> list[ScoredProduct]:
        """
        Score and rank candidate products. Returns top_k ScoredProducts.

        Args:
            candidates: list of Product ORM objects
            user: Django User
            twin_profile: full 5-profile Digital Twin dict
            top_k: number of results to return

        Returns:
            List of ScoredProduct, sorted by trust_adjusted_score descending
        """
        trust_profile = twin_profile.get("trust", {})
        scored: list[ScoredProduct] = []

        for product in candidates:
            sp = self._score_product(product, user, twin_profile, trust_profile)
            scored.append(sp)

        # Sort by trust-adjusted score
        scored.sort(key=lambda x: x.trust_adjusted_score, reverse=True)
        top = scored[:top_k]

        # Add alternatives: for each top product, note what came next
        all_ids = [sp.product.pk for sp in scored]
        for i, sp in enumerate(top):
            alt_ids = [pid for pid in all_ids if pid != sp.product.pk][:3]
            sp.alternative_product_ids = alt_ids

        # Persist scores for evaluation/research
        self._persist_scores(top, user)

        return top

    def _score_product(self, product, user, twin_profile: dict, trust_profile: dict) -> ScoredProduct:
        """Score a single product across all 5 components."""
        sp = ScoredProduct(product=product)

        # Component 1: User Preference Match (content-based)
        pref_score, pref_signals = self.user_pref_scorer.score(product, twin_profile)
        sp.user_preference_score = pref_score
        sp.matched_signals.extend(pref_signals)

        # Component 2: Behavioral Similarity (collaborative)
        beh_score, beh_signals = self.behavioral_scorer.score(product, user, twin_profile)
        sp.behavioral_similarity = beh_score
        sp.matched_signals.extend(beh_signals)

        # Component 3: Product Quality
        qual_score, qual_signals = self.quality_scorer.score(product)
        sp.product_quality_score = qual_score
        sp.matched_signals.extend(qual_signals)

        # Component 4: Popularity
        pop_score, pop_signals = self.popularity_scorer.score(product)
        sp.popularity_score = pop_score
        sp.matched_signals.extend(pop_signals)

        # Component 5: Seasonal Relevance
        sea_score, sea_signals = self.seasonal_scorer.score(product)
        sp.seasonal_score = sea_score
        sp.matched_signals.extend(sea_signals)

        # Weighted final score
        sp.final_score = round(
            WEIGHT_USER_PREFERENCE * pref_score
            + WEIGHT_BEHAVIORAL_SIM * beh_score
            + WEIGHT_PRODUCT_QUALITY * qual_score
            + WEIGHT_POPULARITY * pop_score
            + WEIGHT_SEASONAL * sea_score,
            4
        )

        # Confidence: based on how many signals fired
        signal_coverage = min(len(sp.matched_signals) / 8, 1.0)
        sp.confidence = round(0.5 + 0.5 * signal_coverage, 4)

        # Trust adjustment
        reputation = qual_score  # quality as reputation proxy
        review_sentiment = min(float(product.rating) / 5.0, 1.0)
        sp.trust_adjusted_score, trust_score, trust_explanation = self.trust_adjuster.adjust(
            base_score=sp.final_score,
            trust_profile=trust_profile,
            product_reputation=reputation,
            review_sentiment=review_sentiment,
        )

        # Build reasoning chain
        sp.reasoning_chain = self._build_reasoning_chain(
            product, sp, trust_explanation
        )

        return sp

    @staticmethod
    def _build_reasoning_chain(product, sp: ScoredProduct, trust_explanation: str) -> list[str]:
        """
        Build human-readable reasoning chain for explainable AI output.
        Every recommendation MUST include this chain.
        """
        chain: list[str] = []

        # Lead with strongest signals
        if sp.user_preference_score > 0.5:
            chain.append(
                f"Strong match with your profile (preference score: "
                f"{round(sp.user_preference_score * 100)}%)"
            )
        if sp.behavioral_similarity > 0.3:
            chain.append(
                f"Similar users with your buying patterns also purchased this"
            )
        if sp.product_quality_score > 0.7:
            chain.append(
                f"High-quality product (rating: {product.rating}★, "
                f"{product.review_count} reviews)"
            )
        if sp.popularity_score > 0.5:
            chain.append(f"Popular in the marketplace this season")
        if sp.seasonal_score > 0.7:
            chain.append(f"Recommended for current agricultural season")

        # Matched signals (deduplicated)
        seen = set()
        for sig in sp.matched_signals[:4]:
            if sig not in seen:
                chain.append(sig)
                seen.add(sig)

        # Trust explanation always last
        chain.append(trust_explanation)

        return chain[:7]  # cap at 7 reasons for readability

    @staticmethod
    def _persist_scores(scored_products: list[ScoredProduct], user) -> None:
        """
        Persist recommendation scores to DB for evaluation and research.
        Stored in RecommendationScore model.
        """
        try:
            from ai_engine.research.logger import ResearchLogger
            for sp in scored_products:
                ResearchLogger.log_recommendation_score(
                    user_id=user.id,
                    product_id=sp.product.pk,
                    scores=sp.to_dict(),
                )
        except Exception as exc:
            logger.debug("_persist_scores error (non-critical): %s", exc)


# ── PostgreSQL Candidate Retrieval ─────────────────────────────────────────────

class PostgreSQLRetriever:
    """
    Retrieves recommendation candidates using PostgreSQL Full-Text Search,
    trigram similarity, category matching, tag matching, and preference matching.

    NO vector database required — PostgreSQL is the single source of truth.

    Research contribution:
      "PostgreSQL-Based Retrieval Without External Vector Databases"
    """

    def retrieve(
        self,
        query: str = "",
        twin_profile: dict = None,
        user=None,
        limit: int = 20,
    ) -> list:
        """
        Multi-strategy candidate retrieval from PostgreSQL.

        Strategies (union, deduplicated):
          1. Full-Text Search on name + description
          2. Category preference matching
          3. Tag matching (suitable_crops, badge)
          4. Behavioral preference matching
          5. Historical co-purchase matching
        """
        from marketplace.models import Product
        from django.db.models import Q, F, Value, FloatField
        from django.db.models.functions import Greatest
        from django.contrib.postgres.search import (
            SearchQuery, SearchRank, SearchVector, TrigramSimilarity
        )

        twin_profile = twin_profile or {}
        mp = twin_profile.get("marketplace", {})
        agri = twin_profile.get("agriculture", {})
        health = twin_profile.get("health", {})

        base_qs = Product.objects.filter(
            is_active=True
        ).select_related("category", "merchant__merchant_profile")

        candidate_ids: set[int] = set()
        products_map: dict[int, object] = {}

        # Strategy 1: PostgreSQL Full-Text Search
        if query and len(query.strip()) > 2:
            try:
                search_query = SearchQuery(query, config="english")
                search_vector = SearchVector("name", weight="A") + SearchVector("description", weight="B")
                fts_results = (
                    base_qs
                    .annotate(rank=SearchRank(search_vector, search_query))
                    .filter(rank__gt=0.01)
                    .order_by("-rank")[:10]
                )
                for p in fts_results:
                    candidate_ids.add(p.pk)
                    products_map[p.pk] = p
            except Exception:
                # FTS not available (SQLite fallback) — use icontains
                words = [w for w in query.lower().split() if len(w) > 3]
                q = Q()
                for w in words[:5]:
                    q |= Q(name__icontains=w) | Q(description__icontains=w)
                if q:
                    for p in base_qs.filter(q)[:10]:
                        candidate_ids.add(p.pk)
                        products_map[p.pk] = p

        # Strategy 2: Trigram similarity (requires pg_trgm extension)
        if query and len(query.strip()) > 2:
            try:
                trgm_results = (
                    base_qs
                    .annotate(sim=TrigramSimilarity("name", query))
                    .filter(sim__gte=0.15)
                    .order_by("-sim")[:8]
                )
                for p in trgm_results:
                    candidate_ids.add(p.pk)
                    products_map[p.pk] = p
            except Exception:
                pass  # pg_trgm not available

        # Strategy 3: Category preference matching
        top_cats = mp.get("top_categories", [])
        if top_cats:
            cat_q = Q()
            for cat in top_cats[:4]:
                cat_q |= Q(category__name__icontains=cat)
            for p in base_qs.filter(cat_q).order_by("-rating")[:8]:
                candidate_ids.add(p.pk)
                products_map[p.pk] = p

        # Strategy 4: Crop/tag matching
        crops = agri.get("crops_grown", [])
        if crops:
            crop_q = Q()
            for crop in crops[:4]:
                crop_q |= (
                    Q(suitable_crops__icontains=crop)
                    | Q(name__icontains=crop)
                    | Q(description__icontains=crop)
                )
            for p in base_qs.filter(crop_q).order_by("-rating")[:8]:
                candidate_ids.add(p.pk)
                products_map[p.pk] = p

        # Strategy 5: Health preference matching
        conditions = health.get("health_conditions", [])
        if conditions:
            health_q = Q()
            health_keywords = {
                "diabetes": ["brown rice", "oats", "bitter gourd", "low sugar", "diabetic"],
                "cardiovascular": ["garlic", "omega", "low sodium", "heart"],
                "high_protein": ["lentil", "soybean", "chickpea", "protein"],
            }
            for cond in conditions:
                kws = health_keywords.get(cond, [])
                for kw in kws:
                    health_q |= Q(name__icontains=kw) | Q(description__icontains=kw)
            if health_q:
                for p in base_qs.filter(health_q).order_by("-rating")[:6]:
                    candidate_ids.add(p.pk)
                    products_map[p.pk] = p

        # Strategy 6: Historical co-purchase (collaborative signal)
        if user:
            try:
                recently_bought = self._get_recent_purchase_ids(user)
                if recently_bought:
                    # Find products bought by users who also bought these
                    from orders.models import OrderItem
                    collab_product_ids = (
                        OrderItem.objects
                        .filter(product_id__in=recently_bought[:5])
                        .exclude(order__customer=user)
                        .values_list("product_id", flat=True)
                        .distinct()[:10]
                    )
                    for p in base_qs.filter(pk__in=collab_product_ids):
                        candidate_ids.add(p.pk)
                        products_map[p.pk] = p
            except Exception:
                pass

        # Fallback: top-rated products if too few candidates
        if len(candidate_ids) < 10:
            for p in base_qs.order_by("-rating", "-review_count")[:limit]:
                candidate_ids.add(p.pk)
                products_map[p.pk] = p

        # Return Product objects (deduplicated)
        result = [products_map[pid] for pid in candidate_ids if pid in products_map]
        return result[:limit]

    @staticmethod
    def _get_recent_purchase_ids(user, days: int = 60) -> list[int]:
        try:
            from orders.models import OrderItem
            cutoff = timezone.now() - timedelta(days=days)
            return list(
                OrderItem.objects
                .filter(order__customer=user, order__created_at__gte=cutoff)
                .values_list("product_id", flat=True)
                .distinct()[:20]
            )
        except Exception:
            return []


# ── Singletons ─────────────────────────────────────────────────────────────────
hybrid_engine = HybridRecommendationEngine()
pg_retriever = PostgreSQLRetriever()
