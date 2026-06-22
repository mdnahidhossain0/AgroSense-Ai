"""
ai_engine/digital_twin/twin_engine.py
=======================================
Digital Twin Engine — Continuously Evolving User Intelligence

Generates and updates 5 distinct profiles per user:
  1. HealthPreferenceProfile      — dietary needs, conditions, nutrition goals
  2. AgriculturePreferenceProfile — crops, soil, farming style, disease history
  3. MarketplacePreferenceProfile — buying patterns, budget, category affinities
  4. TrustProfile                 — recommendation acceptance, reliability signals
  5. BehavioralProfile            — session patterns, engagement depth, query types

All profiles update automatically on every significant interaction.
Stored in PostgreSQL as structured JSON with version tracking.

Research contribution:
  "Digital Twin Driven Marketplace Intelligence" — continuous behavioral modeling
  that adapts product discovery to individual farming and health contexts.
"""
from __future__ import annotations

import json
import logging
import math
from datetime import timedelta
from typing import Optional

from django.contrib.auth.models import User
from django.utils import timezone

logger = logging.getLogger(__name__)

# ── Season calendar for Bangladesh ────────────────────────────────────────────
BD_SEASONS = {
    (12, 1, 2): "Rabi (Winter)",
    (3, 4, 5): "Kharif-I (Pre-Monsoon)",
    (6, 7, 8, 9): "Kharif-II (Monsoon)",
    (10, 11): "Rabi Preparation",
}


def current_season() -> str:
    month = timezone.now().month
    for months, name in BD_SEASONS.items():
        if month in months:
            return name
    return "Unknown"


# ── Profile builders ───────────────────────────────────────────────────────────

class HealthProfileBuilder:
    """Builds HealthPreferenceProfile from purchase + chat history."""

    HEALTH_PRODUCT_SIGNALS = {
        "diabetes": ["brown rice", "oats", "bitter gourd", "karela", "fenugreek", "low sugar"],
        "cardiovascular": ["omega", "garlic", "fish", "olive", "flaxseed", "low sodium"],
        "high_protein": ["soybean", "lentil", "chickpea", "egg", "fish", "pulse"],
        "organic_preference": ["organic", "natural", "pesticide-free", "bio", "jैविक"],
        "weight_management": ["low calorie", "high fiber", "oats", "vegetable", "green"],
        "iron_deficiency": ["spinach", "lentil", "moringa", "drumstick", "dates"],
    }

    NUTRIENT_KEYWORDS = {
        "protein": ["lentil", "chickpea", "soybean", "egg", "fish", "pulse"],
        "fiber": ["vegetable", "fruit", "oats", "brown rice", "legume"],
        "vitamin_c": ["tomato", "guava", "lemon", "orange", "bitter gourd"],
        "calcium": ["milk", "dairy", "sesame", "moringa", "leafy greens"],
        "iron": ["spinach", "lentil", "moringa", "dates", "jaggery"],
    }

    def build(self, user: User, purchase_history: list, chat_keywords: list) -> dict:
        """Build health preference profile."""
        conditions = []
        nutrient_interests = []
        dietary_preferences = []

        text_corpus = " ".join(
            [str(p.get("product_name_snapshot", "")) for p in purchase_history]
            + chat_keywords
        ).lower()

        # Detect health condition signals
        for condition, signals in self.HEALTH_PRODUCT_SIGNALS.items():
            if sum(1 for s in signals if s in text_corpus) >= 2:
                conditions.append(condition)

        # Detect nutrient interests
        for nutrient, foods in self.NUTRIENT_KEYWORDS.items():
            if sum(1 for f in foods if f in text_corpus) >= 1:
                nutrient_interests.append(nutrient)

        # Dietary preference
        if "organic" in text_corpus or "natural" in text_corpus:
            dietary_preferences.append("organic")
        if "vegetarian" in text_corpus or "plant-based" in text_corpus:
            dietary_preferences.append("vegetarian")

        return {
            "profile_type": "health",
            "health_conditions": conditions,
            "nutrient_interests": nutrient_interests,
            "dietary_preferences": dietary_preferences,
            "organic_preference_score": min(
                text_corpus.count("organic") + text_corpus.count("natural"), 10
            ) / 10,
            "health_product_affinity": len(conditions) > 0,
            "season": current_season(),
            "last_updated": timezone.now().isoformat(),
        }


class AgricultureProfileBuilder:
    """Builds AgriculturePreferenceProfile from crop scans, purchases, and queries."""

    FARMING_STYLES = {
        "organic": ["organic fertilizer", "compost", "bio pesticide", "neem"],
        "intensive": ["urea", "dap", "chemical fertilizer", "synthetic pesticide"],
        "mixed": ["npk", "integrated pest management", "ipm"],
    }

    def build(self, user: User, purchase_history: list,
              disease_history: list, crops_grown: list) -> dict:
        """Build agriculture preference profile."""
        text = " ".join([
            str(p.get("product_name_snapshot", "")) for p in purchase_history
        ]).lower()

        # Detect farming style
        style_scores = {}
        for style, keywords in self.FARMING_STYLES.items():
            style_scores[style] = sum(1 for kw in keywords if kw in text)

        farming_style = max(style_scores, key=style_scores.get) if any(
            v > 0 for v in style_scores.values()
        ) else "unknown"

        # Disease pattern analysis
        disease_categories = {}
        for disease in disease_history:
            d_lower = disease.lower()
            if any(w in d_lower for w in ["blast", "blight", "rust"]):
                disease_categories["fungal"] = disease_categories.get("fungal", 0) + 1
            elif any(w in d_lower for w in ["aphid", "whitefly", "pest"]):
                disease_categories["pest"] = disease_categories.get("pest", 0) + 1
            elif any(w in d_lower for w in ["virus", "mosaic", "curl"]):
                disease_categories["viral"] = disease_categories.get("viral", 0) + 1

        # Product category affinities from purchases
        category_counts: dict[str, int] = {}
        for item in purchase_history:
            cat = str(item.get("category", "Unknown"))
            category_counts[cat] = category_counts.get(cat, 0) + 1
        top_categories = sorted(category_counts, key=category_counts.get, reverse=True)[:5]

        return {
            "profile_type": "agriculture",
            "crops_grown": crops_grown,
            "farming_style": farming_style,
            "disease_vulnerability": disease_categories,
            "high_risk_diseases": list(disease_categories.keys()),
            "preferred_input_categories": top_categories,
            "experience_level": self._infer_experience(len(purchase_history), crops_grown),
            "seasonal_activity": current_season(),
            "last_updated": timezone.now().isoformat(),
        }

    @staticmethod
    def _infer_experience(purchase_count: int, crops: list) -> str:
        if purchase_count == 0 and not crops:
            return "novice"
        if purchase_count < 5 or len(crops) <= 1:
            return "beginner"
        if purchase_count < 20 or len(crops) <= 3:
            return "intermediate"
        return "experienced"


class MarketplaceProfileBuilder:
    """Builds MarketplacePreferenceProfile from order and wishlist behavior."""

    def build(self, user: User, orders_data: dict, wishlist_cats: list,
              search_history: list) -> dict:
        """Build marketplace preference profile."""
        total_orders = orders_data.get("total_orders", 0)
        total_spent = float(orders_data.get("total_spent", 0))
        avg_order = float(orders_data.get("avg_order_value", 0))
        preferred_cats = orders_data.get("preferred_categories", [])
        purchase_freq = orders_data.get("purchase_frequency", "occasional")

        # Price sensitivity
        if avg_order == 0:
            price_sensitivity = "unknown"
        elif avg_order < 300:
            price_sensitivity = "very_high"
        elif avg_order < 800:
            price_sensitivity = "high"
        elif avg_order < 2000:
            price_sensitivity = "moderate"
        else:
            price_sensitivity = "low"

        # Category affinity scores (purchased + wishlisted)
        all_categories = preferred_cats + wishlist_cats
        cat_scores: dict[str, float] = {}
        for i, cat in enumerate(preferred_cats):
            cat_scores[cat] = cat_scores.get(cat, 0) + (1.0 / (i + 1))  # rank-weighted
        for cat in wishlist_cats:
            cat_scores[cat] = cat_scores.get(cat, 0) + 0.3  # wishlist = weaker signal

        return {
            "profile_type": "marketplace",
            "total_orders": total_orders,
            "total_spent_bdt": total_spent,
            "avg_order_value_bdt": avg_order,
            "budget_range": self._budget_range(avg_order),
            "price_sensitivity": price_sensitivity,
            "category_affinity_scores": cat_scores,
            "top_categories": sorted(cat_scores, key=cat_scores.get, reverse=True)[:5],
            "purchase_frequency": purchase_freq,
            "wishlist_categories": wishlist_cats,
            "recent_search_topics": search_history[-10:] if search_history else [],
            "is_active_buyer": total_orders >= 3,
            "loyalty_tier": self._loyalty_tier(total_orders, total_spent),
            "last_updated": timezone.now().isoformat(),
        }

    @staticmethod
    def _budget_range(avg_order: float) -> str:
        if avg_order == 0:
            return "unknown"
        if avg_order < 500:
            return "low"
        if avg_order < 2000:
            return "medium"
        return "high"

    @staticmethod
    def _loyalty_tier(orders: int, spent: float) -> str:
        if orders == 0:
            return "new"
        if orders < 3 or spent < 1000:
            return "bronze"
        if orders < 10 or spent < 5000:
            return "silver"
        if orders < 25 or spent < 15000:
            return "gold"
        return "platinum"


class TrustProfileBuilder:
    """Builds TrustProfile from recommendation acceptance and feedback signals."""

    def build(self, user: User, recommendation_logs: list, feedback_logs: list) -> dict:
        """Build trust profile from recommendation interaction history."""
        total_recs = len(recommendation_logs)
        accepted = sum(
            1 for r in recommendation_logs if r.get("was_accepted", False)
        )
        purchased_after_rec = sum(
            1 for r in recommendation_logs if r.get("led_to_purchase", False)
        )

        acceptance_rate = (accepted / total_recs) if total_recs > 0 else 0.0
        conversion_rate = (purchased_after_rec / total_recs) if total_recs > 0 else 0.0

        # Feedback sentiment
        positive_feedback = sum(
            1 for f in feedback_logs if f.get("rating", 3) >= 4
        )
        total_feedback = len(feedback_logs)
        satisfaction_rate = (positive_feedback / total_feedback) if total_feedback > 0 else 0.5

        # Trust score: weighted composite
        trust_score = round(
            0.40 * acceptance_rate
            + 0.35 * conversion_rate
            + 0.25 * satisfaction_rate,
            4
        )

        return {
            "profile_type": "trust",
            "trust_score": trust_score,
            "acceptance_rate": round(acceptance_rate, 4),
            "conversion_rate": round(conversion_rate, 4),
            "satisfaction_rate": round(satisfaction_rate, 4),
            "total_recommendations_received": total_recs,
            "total_accepted": accepted,
            "total_led_to_purchase": purchased_after_rec,
            "total_feedback_given": total_feedback,
            "trust_tier": self._trust_tier(trust_score),
            "last_updated": timezone.now().isoformat(),
        }

    @staticmethod
    def _trust_tier(score: float) -> str:
        if score < 0.2:
            return "low"
        if score < 0.5:
            return "developing"
        if score < 0.75:
            return "established"
        return "high"


class BehavioralProfileBuilder:
    """Builds BehavioralProfile from session and engagement patterns."""

    def build(self, user: User, session_data: list, query_history: list) -> dict:
        """Build behavioral profile from interaction patterns."""
        if not session_data:
            return {
                "profile_type": "behavioral",
                "engagement_depth": "low",
                "query_complexity": "simple",
                "primary_use_cases": [],
                "peak_usage_hour": None,
                "avg_session_length_mins": 0,
                "total_sessions": 0,
                "last_updated": timezone.now().isoformat(),
            }

        # Session length distribution
        session_lengths = [s.get("duration_mins", 0) for s in session_data]
        avg_length = sum(session_lengths) / len(session_lengths) if session_lengths else 0

        # Query type distribution
        intent_counts: dict[str, int] = {}
        for q in query_history:
            intent = q.get("intent", "general_chat")
            intent_counts[intent] = intent_counts.get(intent, 0) + 1
        primary_intents = sorted(intent_counts, key=intent_counts.get, reverse=True)[:3]

        # Engagement depth
        avg_msgs = sum(s.get("message_count", 1) for s in session_data) / max(len(session_data), 1)
        if avg_msgs < 3:
            engagement_depth = "low"
        elif avg_msgs < 7:
            engagement_depth = "medium"
        else:
            engagement_depth = "high"

        # Query complexity
        avg_words = sum(
            len(str(q.get("text", "")).split()) for q in query_history
        ) / max(len(query_history), 1)
        if avg_words < 5:
            query_complexity = "simple"
        elif avg_words < 12:
            query_complexity = "moderate"
        else:
            query_complexity = "complex"

        return {
            "profile_type": "behavioral",
            "engagement_depth": engagement_depth,
            "query_complexity": query_complexity,
            "primary_use_cases": primary_intents,
            "avg_session_length_mins": round(avg_length, 1),
            "total_sessions": len(session_data),
            "intent_distribution": intent_counts,
            "last_updated": timezone.now().isoformat(),
        }


# ── Main Twin Engine ───────────────────────────────────────────────────────────

class DigitalTwinEngine:
    """
    Orchestrates all 5 profile builders and keeps the DigitalTwin model
    in sync with live behavioral data.

    Called:
      • After every chat message (lightweight update)
      • After every order (full rebuild)
      • On explicit rebuild request
    """

    def __init__(self):
        self.health_builder = HealthProfileBuilder()
        self.agri_builder = AgricultureProfileBuilder()
        self.marketplace_builder = MarketplaceProfileBuilder()
        self.trust_builder = TrustProfileBuilder()
        self.behavioral_builder = BehavioralProfileBuilder()

    def rebuild_all_profiles(self, user: User) -> dict:
        """
        Full rebuild of all 5 profiles. Called after orders or explicit refresh.
        Returns the complete profile dict saved to DigitalTwin.ai_profile.
        """
        from ai_engine.models import DigitalTwin

        logger.info("DigitalTwinEngine: full rebuild for user=%s", user.id)

        raw = self._collect_all_signals(user)

        health_profile = self.health_builder.build(
            user,
            purchase_history=raw["purchase_history"],
            chat_keywords=raw["chat_keywords"],
        )
        agri_profile = self.agri_builder.build(
            user,
            purchase_history=raw["purchase_history"],
            disease_history=raw["disease_history"],
            crops_grown=raw["crops_grown"],
        )
        marketplace_profile = self.marketplace_builder.build(
            user,
            orders_data=raw["orders_data"],
            wishlist_cats=raw["wishlist_cats"],
            search_history=raw["search_history"],
        )
        trust_profile = self.trust_builder.build(
            user,
            recommendation_logs=raw["recommendation_logs"],
            feedback_logs=raw["feedback_logs"],
        )
        behavioral_profile = self.behavioral_builder.build(
            user,
            session_data=raw["session_data"],
            query_history=raw["query_history"],
        )

        combined_profile = {
            "user_id": user.id,
            "health": health_profile,
            "agriculture": agri_profile,
            "marketplace": marketplace_profile,
            "trust": trust_profile,
            "behavioral": behavioral_profile,
            "rebuild_timestamp": timezone.now().isoformat(),
            "version": 2,  # v2 = 5-profile architecture
        }

        # Persist
        twin, _ = DigitalTwin.objects.get_or_create(user=user)
        twin.ai_profile = combined_profile
        twin.crops_grown = raw["crops_grown"]
        twin.preferred_categories = marketplace_profile.get("top_categories", [])
        twin.disease_history = raw["disease_history"]
        twin.total_orders = raw["orders_data"].get("total_orders", 0)
        twin.total_spent_bdt = raw["orders_data"].get("total_spent", 0)
        twin.avg_order_value = raw["orders_data"].get("avg_order_value", 0)
        twin.budget_range = marketplace_profile.get("budget_range", "unknown")
        twin.purchase_frequency = raw["orders_data"].get("purchase_frequency", "occasional")
        twin.save()

        # Research log
        self._log_twin_update(user, combined_profile, "full_rebuild")

        return combined_profile

    def lightweight_update(self, user: User, message: str, intent: str, entities: list) -> None:
        """
        Fast in-place update after a chat message.
        Does NOT recompute expensive profiles — only updates behavioral signals.
        """
        from ai_engine.models import DigitalTwin
        from ai_engine.local_models.qwen_router import qwen_router

        twin, _ = DigitalTwin.objects.get_or_create(user=user)
        profile = twin.ai_profile or {}

        # Extract preferences from message
        prefs = qwen_router.extract_preferences(message)

        # Update behavioral profile (fast path)
        behavioral = profile.get("behavioral", {})
        intent_dist = behavioral.get("intent_distribution", {})
        intent_dist[intent] = intent_dist.get(intent, 0) + 1
        behavioral["intent_distribution"] = intent_dist
        behavioral["last_message_intent"] = intent
        behavioral["last_updated"] = timezone.now().isoformat()
        profile["behavioral"] = behavioral

        # Update search history in marketplace profile
        mp = profile.get("marketplace", {})
        search_hist = mp.get("recent_search_topics", [])
        if entities:
            search_hist = (search_hist + entities)[-20:]  # keep last 20
        mp["recent_search_topics"] = search_hist
        profile["marketplace"] = mp

        # Update agriculture crops if detected
        if prefs.get("crops"):
            agri = profile.get("agriculture", {})
            existing_crops = set(agri.get("crops_grown", []) + twin.crops_grown)
            existing_crops.update(prefs["crops"])
            agri["crops_grown"] = list(existing_crops)
            profile["agriculture"] = agri
            twin.crops_grown = list(existing_crops)

        # Update health conditions if detected
        if prefs.get("health_conditions"):
            health = profile.get("health", {})
            existing = set(health.get("health_conditions", []))
            existing.update(prefs["health_conditions"])
            health["health_conditions"] = list(existing)
            profile["health"] = health

        twin.ai_profile = profile
        twin.save(update_fields=["ai_profile", "crops_grown"])

    def get_profile(self, user: User, rebuild_if_stale: bool = True) -> dict:
        """Get current Digital Twin profile, rebuilding if stale (>24h)."""
        from ai_engine.models import DigitalTwin

        twin, created = DigitalTwin.objects.get_or_create(user=user)

        if created:
            return self.rebuild_all_profiles(user)

        is_stale = (timezone.now() - twin.last_updated).total_seconds() > 86400
        if is_stale and rebuild_if_stale:
            return self.rebuild_all_profiles(user)

        return twin.ai_profile or {}

    # ── Signal collector ───────────────────────────────────────────────────────

    def _collect_all_signals(self, user: User) -> dict:
        """Gather all raw behavioral signals from the database."""
        from django.db.models import Sum, Count

        signals: dict = {
            "purchase_history": [],
            "orders_data": {},
            "disease_history": [],
            "crops_grown": [],
            "wishlist_cats": [],
            "chat_keywords": [],
            "search_history": [],
            "recommendation_logs": [],
            "feedback_logs": [],
            "session_data": [],
            "query_history": [],
        }

        # ── Orders ────────────────────────────────────────────────────────────
        try:
            from orders.models import Order, OrderItem
            from django.db.models import Sum

            orders = Order.objects.filter(customer=user)
            total_orders = orders.count()
            total_spent = float(orders.aggregate(s=Sum("total_amount"))["s"] or 0)
            avg_order = round(total_spent / total_orders, 2) if total_orders else 0

            items = (
                OrderItem.objects.filter(order__customer=user)
                .select_related("product__category")
                .order_by("-order__created_at")[:50]
            )
            purchase_history = []
            cat_counts: dict[str, int] = {}
            for item in items:
                row = {
                    "product_name_snapshot": item.product_name_snapshot,
                    "product_price_snapshot": float(item.product_price_snapshot or 0),
                    "category": item.product.category.name if item.product and item.product.category else "",
                }
                purchase_history.append(row)
                cat = row["category"]
                if cat:
                    cat_counts[cat] = cat_counts.get(cat, 0) + 1

            preferred_cats = sorted(cat_counts, key=cat_counts.get, reverse=True)[:5]

            if total_orders == 0:
                frequency = "new_user"
            elif total_orders >= 12:
                frequency = "monthly"
            elif total_orders >= 4:
                frequency = "quarterly"
            else:
                frequency = "occasional"

            signals["purchase_history"] = purchase_history
            signals["orders_data"] = {
                "total_orders": total_orders,
                "total_spent": total_spent,
                "avg_order_value": avg_order,
                "preferred_categories": preferred_cats,
                "purchase_frequency": frequency,
            }
        except Exception as exc:
            logger.warning("DigitalTwinEngine: orders signal error: %s", exc)

        # ── Crop disease scans ────────────────────────────────────────────────
        try:
            from crop_disease.models import CropDiseaseScan
            scans = CropDiseaseScan.objects.filter(user=user)
            signals["crops_grown"] = list({s.crop_name for s in scans if s.crop_name})
            signals["disease_history"] = list(
                {s.predicted_class for s in scans if s.predicted_class and not s.is_healthy}
            )
        except Exception:
            pass

        # ── Wishlist ──────────────────────────────────────────────────────────
        try:
            from marketplace.models import WishlistItem
            signals["wishlist_cats"] = list({
                i.product.category.name
                for i in WishlistItem.objects.filter(wishlist__user=user)
                .select_related("product__category")
                if i.product and i.product.category
            })
        except Exception:
            pass

        # ── Chat history (for keyword extraction) ─────────────────────────────
        try:
            from chatbot.models import ChatMessage
            recent_msgs = (
                ChatMessage.objects.filter(session__user=user, role="user")
                .order_by("-created_at")
                .values_list("content", flat=True)[:30]
            )
            all_words = []
            for msg in recent_msgs:
                all_words.extend(msg.lower().split())
            signals["chat_keywords"] = all_words
        except Exception:
            pass

        # ── Research logs (recommendation feedback) ───────────────────────────
        try:
            from ai_engine.research.logger import ResearchLogger
            signals["recommendation_logs"] = ResearchLogger.get_recommendation_logs(user)
            signals["feedback_logs"] = ResearchLogger.get_feedback_logs(user)
            signals["query_history"] = ResearchLogger.get_query_history(user)
        except Exception:
            pass

        # ── Session data ──────────────────────────────────────────────────────
        try:
            from chatbot.models import ChatSession
            sessions = ChatSession.objects.filter(user=user).order_by("-updated_at")[:20]
            signals["session_data"] = [
                {
                    "id": s.pk,
                    "duration_mins": max(
                        round((s.updated_at - s.created_at).total_seconds() / 60, 1), 0
                    ),
                    "message_count": s.messages.count(),
                }
                for s in sessions
            ]
        except Exception:
            pass

        return signals

    # ── Research logging ───────────────────────────────────────────────────────

    @staticmethod
    def _log_twin_update(user: User, profile: dict, reason: str) -> None:
        """Log Digital Twin update to research store."""
        try:
            from ai_engine.research.logger import ResearchLogger
            ResearchLogger.log_twin_update(
                user_id=user.id,
                profile_summary={
                    "trust_score": profile.get("trust", {}).get("trust_score", 0),
                    "total_orders": profile.get("marketplace", {}).get("total_orders", 0),
                    "farming_style": profile.get("agriculture", {}).get("farming_style", "unknown"),
                    "engagement_depth": profile.get("behavioral", {}).get("engagement_depth", "low"),
                    "health_conditions": profile.get("health", {}).get("health_conditions", []),
                },
                reason=reason,
            )
        except Exception:
            pass


# ── Singleton ──────────────────────────────────────────────────────────────────
digital_twin_engine = DigitalTwinEngine()
