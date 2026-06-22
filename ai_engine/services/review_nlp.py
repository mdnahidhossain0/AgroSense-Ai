"""
ai_engine/services/review_nlp.py
==================================
Review Intelligence Engine — Local NLP Only

Implements all review analysis using rule-based + lightweight NLP.
NO Gemini required for review analysis.

Capabilities:
  • Sentiment Analysis          (positive/negative/neutral, score 0–100)
  • Aspect Extraction           (quality, delivery, price, freshness, packaging)
  • Complaint Detection         (flags specific complaint categories)
  • Review Quality Detection    (spam, helpful, detailed, verified)
  • Topic Extraction            (what the review is actually about)
  • Product Reputation Score    (composite from all reviews)
  • Merchant Reputation Score   (composite across all products)
  • Review Trust Score          (how trustworthy is this review)

Research contribution:
  "Cost-Efficient Local NLP for Agri-Commerce Review Intelligence"
"""
from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ── Lexicons ───────────────────────────────────────────────────────────────────
# Agriculture + marketplace domain-specific sentiment lexicons

POSITIVE_LEXICON = {
    # Quality / effectiveness
    "excellent", "outstanding", "superb", "fantastic", "amazing", "wonderful",
    "great", "good", "perfect", "best", "recommend", "love", "liked", "happy",
    "satisfied", "pleased", "impressed", "works", "effective", "efficient",
    # Agriculture specific
    "harvest", "yield", "growth", "healthy", "fresh", "organic", "pure",
    "germinated", "sprouted", "strong", "robust", "natural", "quality",
    # Delivery / service
    "fast", "quick", "timely", "on time", "safe", "intact", "packed",
    "original", "genuine", "authentic", "value", "worth", "affordable",
    # Bengali positives
    "ভালো", "চমৎকার", "অসাধারণ", "উত্তম", "মনে ধরেছে", "সুন্দর",
}

NEGATIVE_LEXICON = {
    # Quality issues
    "bad", "poor", "terrible", "awful", "horrible", "worst", "disappointed",
    "disappointing", "fake", "counterfeit", "useless", "waste", "defective",
    "broken", "damaged", "expired", "stale", "rotten", "spoiled",
    # Agriculture specific negatives
    "no effect", "no result", "didn't work", "didn't germinate", "dead",
    "pest", "disease", "failed", "wilted", "yellow", "dried",
    # Delivery negatives
    "late", "delayed", "missing", "wrong", "incorrect", "overpriced",
    "expensive", "slow", "leaking", "crushed", "torn",
    # Bengali negatives
    "খারাপ", "বাজে", "নকল", "ভেজাল", "কাজ করে না", "বেশি দাম",
}

NEGATION_WORDS = {"not", "no", "never", "don't", "doesn't", "didn't", "wasn't", "isn't", "aren't"}

# Aspect keywords
ASPECT_LEXICONS = {
    "quality": ["quality", "effective", "works", "results", "performance", "pure", "genuine"],
    "price": ["price", "cost", "expensive", "cheap", "affordable", "value", "worth", "দাম"],
    "delivery": ["delivery", "shipping", "arrived", "packaging", "packed", "courier", "সময়"],
    "freshness": ["fresh", "stale", "expired", "rotten", "smell", "color", "তাজা", "পচা"],
    "quantity": ["quantity", "amount", "size", "weight", "kg", "litre", "packing", "পরিমাণ"],
    "customer_service": ["service", "support", "seller", "merchant", "response", "helpful"],
}

COMPLAINT_PATTERNS = {
    "expired_product": [
        r"expir\w+", r"expired", r"stale", r"mold\w*", r"rotten",
        r"bad smell", r"স্মেল", r"পচা", r"মেয়াদ শেষ",
    ],
    "wrong_product": [
        r"wrong product", r"incorrect", r"different from", r"not as described",
        r"not what i ordered", r"মিলে না", r"ভুল পণ্য",
    ],
    "fake_product": [
        r"fake", r"counterfeit", r"not original", r"duplicate", r"নকল", r"ভেজাল",
    ],
    "delivery_issue": [
        r"late delivery", r"delayed", r"never arrived", r"damaged in transit",
        r"missing", r"দেরি", r"পৌঁছায়নি",
    ],
    "price_complaint": [
        r"too expensive", r"overpriced", r"not worth", r"market price",
        r"cheaper elsewhere", r"দাম বেশি",
    ],
    "quality_complaint": [
        r"no effect", r"doesn'?t work", r"did not work", r"wasted money",
        r"useless", r"কাজ করে না", r"অকেজো",
    ],
}

SPAM_SIGNALS = [
    r"^(good|great|ok|nice|fine)\.?$",       # Single-word non-informative
    r"(.)\1{5,}",                              # Repeated characters (aaaaa)
    r"^\d+$",                                  # Only numbers
    r"^[\W\s]+$",                              # Only punctuation/spaces
]

QUALITY_SIGNALS = {
    "specific_mention": [r"\d+\s*(kg|litre|ml|gm|acre|decimal|bigha)", r"my crop", r"my farm"],
    "helpful_detail": [r"because", r"however", r"although", r"but", r"compared to"],
    "verified_language": [r"i (used|bought|tried|applied|planted)", r"after \d+ (days|weeks)"],
}


# ── Analysis result containers ─────────────────────────────────────────────────

@dataclass
class ReviewAnalysis:
    """Full NLP analysis result for a single review."""
    review_id: int
    sentiment: str = "neutral"          # "positive" | "negative" | "neutral"
    sentiment_score: float = 50.0       # 0–100
    aspects: dict = field(default_factory=dict)          # aspect → "positive"|"negative"|"neutral"
    complaints: list = field(default_factory=list)        # list of complaint categories
    is_spam: bool = False
    quality_tier: str = "basic"         # "spam" | "basic" | "helpful" | "detailed"
    topics: list = field(default_factory=list)
    trust_score: float = 0.5            # 0–1


@dataclass
class ProductReputation:
    """Aggregated reputation for a product from all its reviews."""
    product_id: int
    reputation_score: float = 0.0       # 0–100
    sentiment_distribution: dict = field(default_factory=dict)
    top_aspects: dict = field(default_factory=dict)
    main_complaints: list = field(default_factory=list)
    total_reviews: int = 0
    helpful_review_count: int = 0
    spam_count: int = 0
    avg_trust_score: float = 0.5
    summary_snippets: list = field(default_factory=list)


# ── Core NLP engine ───────────────────────────────────────────────────────────

class ReviewNLPEngine:
    """
    Local NLP engine for review analysis.
    No external API calls. No LLM required.

    Performance: ~1–5ms per review (pure Python, no model loading).
    """

    def analyze_review(self, review_id: int, text: str, rating: int,
                       is_verified: bool = False) -> ReviewAnalysis:
        """Full NLP analysis of a single review."""
        result = ReviewAnalysis(review_id=review_id)

        if not text or not text.strip():
            result.is_spam = True
            result.quality_tier = "spam"
            result.trust_score = 0.1
            return result

        text_lower = text.lower()
        tokens = re.findall(r"\b\w+\b", text_lower)

        # Spam detection
        result.is_spam = self._detect_spam(text)
        if result.is_spam:
            result.quality_tier = "spam"
            result.trust_score = 0.1
            result.sentiment = "neutral"
            result.sentiment_score = 50.0
            return result

        # Sentiment analysis
        result.sentiment, result.sentiment_score = self._analyze_sentiment(tokens, rating)

        # Aspect extraction
        result.aspects = self._extract_aspects(text_lower, tokens)

        # Complaint detection
        result.complaints = self._detect_complaints(text_lower)

        # Quality detection
        result.quality_tier = self._assess_quality(text, tokens)

        # Topic extraction
        result.topics = self._extract_topics(tokens)

        # Trust score
        result.trust_score = self._compute_trust_score(
            result, is_verified, len(tokens)
        )

        return result

    def compute_product_reputation(
        self, product_id: int, reviews: list
    ) -> ProductReputation:
        """
        Aggregate NLP analysis across all reviews for a product.
        Returns ProductReputation with composite reputation score.
        """
        rep = ProductReputation(product_id=product_id)

        if not reviews:
            return rep

        analyses = []
        sentiment_dist = {"positive": 0, "negative": 0, "neutral": 0}
        all_aspects: dict[str, list[str]] = {}
        all_complaints: list[str] = []
        trust_scores: list[float] = []

        for review in reviews:
            analysis = self.analyze_review(
                review_id=review.pk,
                text=review.comment or "",
                rating=review.rating,
                is_verified=review.is_verified_purchase,
            )
            analyses.append(analysis)

            if not analysis.is_spam:
                sentiment_dist[analysis.sentiment] += 1
                trust_scores.append(analysis.trust_score)
                all_complaints.extend(analysis.complaints)

                for aspect, sent in analysis.aspects.items():
                    if aspect not in all_aspects:
                        all_aspects[aspect] = []
                    all_aspects[aspect].append(sent)
            else:
                rep.spam_count += 1

        rep.total_reviews = len(reviews)
        rep.helpful_review_count = sum(
            1 for a in analyses if a.quality_tier in ("helpful", "detailed")
        )
        rep.sentiment_distribution = sentiment_dist
        rep.avg_trust_score = sum(trust_scores) / max(len(trust_scores), 1)

        # Top aspects (majority sentiment)
        for aspect, sentiments in all_aspects.items():
            pos = sentiments.count("positive")
            neg = sentiments.count("negative")
            rep.top_aspects[aspect] = "positive" if pos >= neg else "negative"

        # Main complaint categories (most frequent)
        from collections import Counter
        complaint_counter = Counter(all_complaints)
        rep.main_complaints = [c for c, _ in complaint_counter.most_common(3)]

        # Reputation score (0–100)
        rep.reputation_score = self._compute_reputation_score(
            reviews=reviews,
            sentiment_dist=sentiment_dist,
            trust_scores=trust_scores,
            spam_count=rep.spam_count,
        )

        # Summary snippets (best and worst)
        rep.summary_snippets = self._extract_summary_snippets(analyses, reviews)

        return rep

    def compute_merchant_reputation(
        self, merchant_id: int, all_product_reviews: list
    ) -> dict:
        """
        Aggregate reputation across all of a merchant's products.
        Returns merchant-level reputation dict.
        """
        if not all_product_reviews:
            return {"merchant_id": merchant_id, "reputation_score": 0.0, "total_reviews": 0}

        total_rating_sum = 0
        total_count = 0
        complaint_counts: dict[str, int] = {}

        for review in all_product_reviews:
            total_rating_sum += review.rating
            total_count += 1

            if review.comment:
                complaints = self._detect_complaints(review.comment.lower())
                for c in complaints:
                    complaint_counts[c] = complaint_counts.get(c, 0) + 1

        avg_rating = total_rating_sum / total_count if total_count else 0

        # Merchant reputation: weighted by rating and complaint severity
        complaint_penalty = min(sum(complaint_counts.values()) * 0.02, 0.20)
        raw_score = (avg_rating / 5.0) * 100
        merchant_score = max(raw_score - complaint_penalty * 100, 0)

        return {
            "merchant_id": merchant_id,
            "reputation_score": round(merchant_score, 1),
            "avg_rating": round(avg_rating, 2),
            "total_reviews": total_count,
            "complaint_categories": complaint_counts,
            "main_issue": max(complaint_counts, key=complaint_counts.get) if complaint_counts else None,
        }

    # ── Private methods ────────────────────────────────────────────────────────

    def _analyze_sentiment(self, tokens: list[str], rating: int) -> tuple[str, float]:
        """
        Lexicon-based sentiment analysis with negation handling.
        Rating provides a strong prior; lexicon refines it.
        """
        pos_hits = 0
        neg_hits = 0
        negate = False

        for i, token in enumerate(tokens):
            if token in NEGATION_WORDS:
                negate = True
                continue
            if token in POSITIVE_LEXICON:
                if negate:
                    neg_hits += 1
                else:
                    pos_hits += 1
                negate = False
            elif token in NEGATIVE_LEXICON:
                if negate:
                    pos_hits += 1
                else:
                    neg_hits += 1
                negate = False
            else:
                negate = False  # reset after any non-negation word

        # Combine lexicon signal (40%) with rating (60%)
        rating_norm = (rating - 1) / 4.0  # 1→0, 5→1

        total_hits = pos_hits + neg_hits
        if total_hits > 0:
            lexicon_score = pos_hits / total_hits
        else:
            lexicon_score = rating_norm

        combined = 0.60 * rating_norm + 0.40 * lexicon_score
        score = round(combined * 100, 1)

        if score >= 60:
            sentiment = "positive"
        elif score <= 40:
            sentiment = "negative"
        else:
            sentiment = "neutral"

        return sentiment, score

    def _extract_aspects(self, text_lower: str, tokens: list[str]) -> dict[str, str]:
        """Extract aspects and their sentiments."""
        aspects: dict[str, str] = {}

        for aspect, keywords in ASPECT_LEXICONS.items():
            if any(kw in text_lower for kw in keywords):
                # Determine sentiment for this aspect
                window = text_lower
                for kw in keywords:
                    if kw in window:
                        idx = window.find(kw)
                        context = window[max(0, idx-30):idx+50]
                        context_tokens = context.split()

                        pos = sum(1 for t in context_tokens if t in POSITIVE_LEXICON)
                        neg = sum(1 for t in context_tokens if t in NEGATIVE_LEXICON)

                        if pos > neg:
                            aspects[aspect] = "positive"
                        elif neg > pos:
                            aspects[aspect] = "negative"
                        else:
                            aspects[aspect] = "neutral"
                        break

        return aspects

    def _detect_complaints(self, text_lower: str) -> list[str]:
        """Detect specific complaint categories using regex patterns."""
        complaints = []
        for category, patterns in COMPLAINT_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, text_lower):
                    complaints.append(category)
                    break
        return complaints

    def _detect_spam(self, text: str) -> bool:
        """Detect spam/low-quality reviews."""
        text_stripped = text.strip()
        if len(text_stripped) < 5:
            return True
        for pattern in SPAM_SIGNALS:
            if re.match(pattern, text_stripped.lower()):
                return True
        return False

    def _assess_quality(self, text: str, tokens: list[str]) -> str:
        """Assess review quality tier."""
        word_count = len(tokens)

        # Check for quality signals
        specific = any(
            re.search(p, text.lower())
            for p in QUALITY_SIGNALS["specific_mention"]
        )
        helpful = any(
            re.search(p, text.lower())
            for p in QUALITY_SIGNALS["helpful_detail"]
        )
        verified_lang = any(
            re.search(p, text.lower())
            for p in QUALITY_SIGNALS["verified_language"]
        )

        if word_count >= 40 and (specific or verified_lang) and helpful:
            return "detailed"
        elif word_count >= 15 and (specific or helpful or verified_lang):
            return "helpful"
        elif word_count >= 5:
            return "basic"
        else:
            return "spam"

    def _extract_topics(self, tokens: list[str]) -> list[str]:
        """Extract main topics from a review."""
        topic_map = {
            "effectiveness": ["works", "effective", "result", "effect", "helped", "improved"],
            "value": ["price", "worth", "value", "money", "cheap", "expensive", "cost"],
            "quality": ["quality", "genuine", "original", "pure", "natural", "organic"],
            "delivery": ["delivery", "shipping", "arrived", "packaging", "courier", "time"],
            "freshness": ["fresh", "stale", "smell", "color", "texture", "taste"],
        }
        topics = []
        for topic, keywords in topic_map.items():
            if any(kw in tokens for kw in keywords):
                topics.append(topic)
        return topics

    def _compute_trust_score(
        self, analysis: ReviewAnalysis, is_verified: bool, word_count: int
    ) -> float:
        """Compute how trustworthy this review is."""
        score = 0.0

        if analysis.is_spam:
            return 0.05

        # Verified purchase is a very strong trust signal
        if is_verified:
            score += 0.40

        # Quality tier
        quality_scores = {"detailed": 0.35, "helpful": 0.25, "basic": 0.10, "spam": 0.0}
        score += quality_scores.get(analysis.quality_tier, 0.10)

        # Word count (more words = more informative)
        score += min(word_count / 100, 0.20)

        # Specific topics mentioned = credible
        if analysis.topics:
            score += min(len(analysis.topics) * 0.03, 0.15)

        # No complaints = slightly less differentiated (could be lazy positive)
        if analysis.sentiment == "positive" and not analysis.complaints:
            score *= 0.90  # slight dampening

        return round(min(score, 1.0), 4)

    def _compute_reputation_score(
        self,
        reviews: list,
        sentiment_dist: dict,
        trust_scores: list,
        spam_count: int,
    ) -> float:
        """Compute overall product reputation score 0–100."""
        if not reviews:
            return 0.0

        total = len(reviews)
        valid = total - spam_count

        # Average rating component (50%)
        avg_rating = sum(r.rating for r in reviews) / total
        rating_component = (avg_rating / 5.0) * 50

        # Sentiment ratio component (30%)
        pos = sentiment_dist.get("positive", 0)
        neg = sentiment_dist.get("negative", 0)
        sentiment_ratio = pos / valid if valid > 0 else 0.5
        sentiment_component = sentiment_ratio * 30

        # Trust weighted component (20%)
        avg_trust = sum(trust_scores) / len(trust_scores) if trust_scores else 0.5
        trust_component = avg_trust * 20

        # Spam penalty
        spam_rate = spam_count / total if total > 0 else 0
        spam_penalty = spam_rate * 10

        score = rating_component + sentiment_component + trust_component - spam_penalty
        return round(max(score, 0.0), 1)

    def _extract_summary_snippets(
        self, analyses: list[ReviewAnalysis], reviews: list
    ) -> list[str]:
        """Extract most informative review snippets."""
        snippets = []
        review_map = {r.pk: r for r in reviews}

        # Best positive snippet
        for analysis in analyses:
            if (analysis.sentiment == "positive"
                    and analysis.quality_tier in ("helpful", "detailed")
                    and analysis.review_id in review_map):
                text = review_map[analysis.review_id].comment or ""
                if len(text) > 20:
                    snippets.append(text[:150].strip() + "...")
                    break

        # Most informative negative snippet
        for analysis in analyses:
            if (analysis.sentiment == "negative"
                    and analysis.quality_tier in ("helpful", "detailed")
                    and analysis.review_id in review_map):
                text = review_map[analysis.review_id].comment or ""
                if len(text) > 20:
                    snippets.append(text[:150].strip() + "...")
                    break

        return snippets


# ── Singleton ──────────────────────────────────────────────────────────────────
review_nlp_engine = ReviewNLPEngine()
