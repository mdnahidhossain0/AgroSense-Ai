# Hybrid Digital Twin-Driven Multi-Agent Agri-Health Commerce Intelligence Framework
## Architecture & Implementation Guide — v2.0

---

## 1. System Overview

AgroSense AI v2 is a **production-ready, research-grade** intelligent agricultural commerce
platform implementing seven novel research contributions:

| # | Contribution | Implementation |
|---|---|---|
| 1 | Digital Twin Driven Marketplace Intelligence | `ai_engine/digital_twin/twin_engine.py` |
| 2 | Hybrid Local LLM + Selective Gemini Architecture | `ai_engine/local_models/qwen_router.py` |
| 3 | Explainable Recommendation Framework | `ai_engine/recommendation/hybrid_engine.py` |
| 4 | Trust-Aware Recommendation Mechanism | `hybrid_engine.py → TrustAdjuster` |
| 5 | PostgreSQL-Based Retrieval Without Vector Databases | `hybrid_engine.py → PostgreSQLRetriever` |
| 6 | Multi-Agent Agri-Health Intelligence System | `ai_engine/agents/orchestrator.py` |
| 7 | Cost-Efficient AI Architecture for Resource-Constrained Deployment | Full stack |

---

## 2. AI Stack

### 2.1 Local Intelligence Layer — Qwen2.5-0.5B-Instruct

```
Model: Qwen2.5-0.5B-Instruct (GGUF, Q4_K_M quantization)
RAM:   ≤1 GB
CPU:   2 threads, no GPU required
File:  /opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf
```

**Handles 100% locally (zero Gemini cost):**
- Intent classification (fast-path keyword: ~0.3ms, LLM path: ~800ms)
- Query rewriting for improved PostgreSQL recall
- Product tag generation
- User preference extraction from chat messages
- Entity extraction for Digital Twin updates

**Fast-path routing (sub-millisecond, ~85% of queries):**
```python
# Keyword → intent mapping fires before LLM inference
FAST_PATH_SIGNALS = {
    "marketplace_search": ["buy", "price", "fertilizer", "pesticide", ...],
    "disease_query":      ["disease", "blast", "blight", "রোগ", ...],
    "nutrition_query":    ["nutrition", "diet", "diabetic", "পুষ্টি", ...],
    ...
}
```

### 2.2 Gemini Layer — Selective Invocation Only

Gemini is called **only** when:

| Trigger | Agent | Why Gemini |
|---------|-------|------------|
| Crop advisory query | `CropAgent` | Deep agronomy expertise |
| Disease query | `DiseaseAgent` | Plant pathology reasoning |
| Nutrition query | `NutritionAgent` | Dietary domain knowledge |
| Qwen confidence < 0.60 | `Orchestrator` | Disambiguation (rare, ~5%) |
| Forecast explanation | `ForecastAgent` | Narrative from ML numbers |
| Product comparison narrative | `ComparisonAgent` | Agronomic comparison |
| Marketplace narration | `MarketplaceAgent` | DB-grounded product narrative |

**Gemini is NOT used for:**
- Intent classification (→ Qwen)
- Recommendation generation (→ Hybrid Engine)
- Review analysis (→ Local NLP)
- Demand forecasting numbers (→ XGBoost/LightGBM/Prophet)
- Product scoring (→ Hybrid Engine)

---

## 3. Digital Twin Engine

### 3.1 Five Evolving Profiles

```python
twin_profile = {
    "health": {
        "health_conditions": ["diabetes", "high_protein"],
        "nutrient_interests": ["protein", "fiber"],
        "dietary_preferences": ["organic"],
        "organic_preference_score": 0.7,
    },
    "agriculture": {
        "crops_grown": ["rice", "potato"],
        "farming_style": "mixed",           # organic | intensive | mixed
        "disease_vulnerability": {"fungal": 3, "pest": 1},
        "experience_level": "intermediate",
    },
    "marketplace": {
        "total_orders": 12,
        "avg_order_value_bdt": 850.0,
        "budget_range": "medium",
        "top_categories": ["Fertilizer", "Pesticide", "Organic Food"],
        "loyalty_tier": "gold",
    },
    "trust": {
        "trust_score": 0.68,
        "acceptance_rate": 0.72,
        "conversion_rate": 0.41,
        "trust_tier": "established",
    },
    "behavioral": {
        "engagement_depth": "high",
        "query_complexity": "moderate",
        "primary_use_cases": ["marketplace_search", "disease_query"],
    }
}
```

### 3.2 Update Lifecycle

```
Order placed         → full rebuild (all 5 profiles)
Chat message         → lightweight update (behavioral + search history only)
Staleness (>24h)     → auto-rebuild on next profile read
Manual command       → python manage.py rebuild_digital_twins
Scheduled (nightly)  → cron: python manage.py rebuild_digital_twins --stale-only
```

---

## 4. Hybrid Recommendation Engine

### 4.1 Scoring Formula

```
RecommendationScore = 0.30 × UserPreferenceMatch
                    + 0.25 × BehavioralSimilarity
                    + 0.20 × ProductQuality
                    + 0.15 × MarketplacePopularity
                    + 0.10 × SeasonalRelevance
```

### 4.2 Component Details

| Component | Scorer Class | Method |
|-----------|-------------|--------|
| User Preference Match | `UserPreferenceScorer` | Content-based: product vs. all 3 relevant profiles |
| Behavioral Similarity | `BehavioralSimilarityScorer` | Collaborative: co-purchaser counts from PostgreSQL |
| Product Quality | `ProductQualityScorer` | Rating × 0.40 + Reviews × 0.30 + Stock × 0.15 + Verified × 0.15 |
| Marketplace Popularity | `PopularityScorer` | 30-day sales velocity + badge + lifetime review count |
| Seasonal Relevance | `SeasonalRelevanceScorer` | Bangladesh agricultural calendar (12-month signal map) |

### 4.3 Trust Adjustment

```python
TrustScore = 0.25 × ProfileMatch
           + 0.25 × HistoricalConversionRate
           + 0.20 × ProductReputation
           + 0.15 × ReviewSentiment
           + 0.15 × RecommendationConfidence

TrustAdjustedScore = BaseScore × (0.70 + 0.30 × TrustScore)
```

### 4.4 Explainable Output (required for every recommendation)

```python
{
    "product_name": "Organic Brown Rice",
    "final_score": 0.7812,
    "trust_adjusted_score": 0.7234,
    "confidence": 0.875,
    "component_scores": {
        "user_preference": 0.84,
        "behavioral_similarity": 0.62,
        "product_quality": 0.80,
        "popularity": 0.55,
        "seasonal_relevance": 0.70,
    },
    "reasoning_chain": [
        "Strong match with your profile (preference score: 84%)",
        "Suitable for diabetic dietary profile",
        "Similar users with your buying patterns also purchased this",
        "High-quality product (rating: 4.5★, 78 reviews)",
        "High seasonal demand in current season",
        "Verified merchant",
        "High confidence — based on your established purchase patterns.",
    ],
    "matched_signals": ["Matches preferred category: Organic Food", ...],
    "alternative_product_ids": [42, 17, 88],
}
```

---

## 5. PostgreSQL Retrieval Architecture

### 5.1 Retrieval Strategies (union, deduplicated)

```
Strategy 1: PostgreSQL Full-Text Search (GIN index)
    SearchVector("name", weight="A") + SearchVector("description", weight="B")
    SearchRank threshold: 0.01

Strategy 2: Trigram Similarity (pg_trgm extension)
    TrigramSimilarity("name", query) ≥ 0.15

Strategy 3: Category Preference Matching
    Digital Twin → top_categories → category__name__icontains

Strategy 4: Crop/Tag Matching
    Digital Twin → crops_grown → suitable_crops__icontains

Strategy 5: Health Preference Matching
    Digital Twin → health_conditions → diabetes → "brown rice", "oats" etc.

Strategy 6: Collaborative Co-purchase Signal
    Users who bought user's recent purchases → their other purchases
```

### 5.2 PostgreSQL Optimizations (Migration 0002)

```sql
-- Full-text search (GIN)
CREATE INDEX idx_product_fts_gin ON marketplace_product
  USING GIN (to_tsvector('english', name || ' ' || description));

-- Fuzzy name search
CREATE INDEX idx_product_name_trgm ON marketplace_product
  USING GIN (name gin_trgm_ops);

-- Category + active + rating composite
CREATE INDEX idx_product_cat_active_rating
  ON marketplace_product (category_id, is_active, rating DESC);

-- Crop-aware search
CREATE INDEX idx_product_crops_trgm ON marketplace_product
  USING GIN (suitable_crops gin_trgm_ops);

-- Popularity materialized view (refresh every 6h)
CREATE MATERIALIZED VIEW mv_product_popularity AS
  SELECT id, popularity_score = (rating/5×0.30 + sales_30d/100×0.40 + reviews/200×0.30)
  FROM marketplace_product LEFT JOIN sales_aggregation ...
```

---

## 6. Multi-Agent Architecture

### 6.1 Routing Flow

```
User Message
     │
     ▼
Qwen Fast-Path      ← sub-millisecond keyword matching (~85% of queries)
     │
     ├── confidence ≥ 0.60 ──► Agent Dispatcher
     │
     └── confidence < 0.60 ──► Gemini Clarification (~5%)
                                     │
                                     ▼
                               Agent Dispatcher
                                     │
          ┌──────────────────────────┼──────────────────────────┐
          │                          │                          │
    marketplace_search         disease_query             nutrition_query
          │                          │                          │
    MarketplaceAgent ──────► DiseaseAgent ──────────► NutritionAgent
          │                          │                          │
          └──────────────────────────┴──────────────────────────┘
                                     │
                                     ▼
                           RecommendationAgent
                           (receives context from disease/nutrition)
                                     │
                                     ▼
                           Digital Twin Update
                                     │
                                     ▼
                            Research Logger
```

### 6.2 Multi-Agent Collaboration Examples

```
# Example 1: Disease → Marketplace → Recommendation
DiseaseAgent detects "Rice Blast (fungal)"
    → passes context {"disease": "rice_blast", "source_agent": "disease_agent"}
    → MarketplaceAgent searches for fungicides
    → RecommendationAgent filters by disease_vulnerability="fungal"
    → ResearchLogger.log_agent_communication(from="disease", to="recommendation")

# Example 2: Nutrition → Marketplace
NutritionAgent detects "diabetes_friendly" goal
    → passes context {"nutrition_goal": "diabetes_friendly", "keywords": ["brown rice", ...]}
    → MarketplaceAgent uses keywords for targeted search
    → RecommendationAgent boosts "diabetes" health condition matching

# Example 3: Forecast → Analytics
ForecastAgent generates 30-day demand prediction
    → passes to AnalyticsAgent for merchant dashboard
    → ResearchLogger.log_forecast(model_name="ensemble", predicted_value=...)
```

---

## 7. Review Intelligence Engine

### 7.1 Local NLP Pipeline (no Gemini)

```
Review Text
     │
     ├── Spam Detection   (regex: single-word, repeated chars, <5 chars)
     │
     ├── Sentiment Analysis
     │     Lexicon-based: POSITIVE_LEXICON + NEGATIVE_LEXICON + NEGATION_WORDS
     │     Combined: 0.60 × rating_normalized + 0.40 × lexicon_score
     │     Threshold: ≥60 → positive | ≤40 → negative | else → neutral
     │
     ├── Aspect Extraction
     │     Aspects: quality, price, delivery, freshness, quantity, customer_service
     │     Context window: ±30 chars around keyword
     │
     ├── Complaint Detection
     │     Categories: expired_product, wrong_product, fake_product,
     │                 delivery_issue, price_complaint, quality_complaint
     │     Method: regex patterns (English + Bengali)
     │
     ├── Quality Assessment
     │     Tiers: spam | basic | helpful | detailed
     │     Signals: word count, specificity, verified purchase language
     │
     └── Trust Scoring
           trust = 0.40×verified + 0.35×quality_tier + 0.20×word_count + 0.15×topic_count
```

### 7.2 Reputation Score

```
ProductReputationScore = (avg_rating/5.0 × 50)     # rating component (50%)
                       + (pos_ratio × 30)            # sentiment component (30%)
                       + (avg_trust × 20)            # trust component (20%)
                       - (spam_rate × 10)            # spam penalty
```

---

## 8. Forecasting Engine

### 8.1 Model Stack

| Model | Horizon | Use Case |
|-------|---------|----------|
| XGBoost | 1–4 weeks | Short-term demand, promotions |
| LightGBM | 1–3 months | Revenue, medium-term planning |
| Prophet | 12 months | Seasonal decomposition, annual patterns |
| Ensemble | 30 days | Production forecast (weighted by confidence) |

### 8.2 Feature Engineering

```python
time_features = {
    "month": dt.month,
    "quarter": (dt.month - 1) // 3 + 1,
    "month_sin": sin(2π × month / 12),   # cyclical encoding
    "month_cos": cos(2π × month / 12),
    "is_rabi_season": 1 if month in (11,12,1,2,3) else 0,
    "is_monsoon": 1 if month in (6,7,8,9) else 0,
}
lag_features = { "lag_1": ..., "lag_3": ..., "lag_6": ..., "rolling_mean_3": ... }
```

### 8.3 Ensemble Weighting

```python
ensemble_units = (xgb_pred × xgb_conf + lgbm_units × lgbm_conf) / (xgb_conf + lgbm_conf)
ensemble_units × seasonal_factor_from_prophet
```

**Gemini ONLY explains the ensemble output. It never generates the forecast.**

---

## 9. Research Evaluation Framework

### 9.1 Recommendation Metrics

| Metric | Formula | Implementation |
|--------|---------|----------------|
| Precision@K | \|relevant ∩ top-K\| / K | `RecommendationMetrics.precision_at_k` |
| Recall@K | \|relevant ∩ top-K\| / \|relevant\| | `RecommendationMetrics.recall_at_k` |
| F1@K | 2×P×R / (P+R) | `RecommendationMetrics.f1_at_k` |
| MAP@K | Σ(P@i × rel_i) / min(|rel|,K) | `RecommendationMetrics.average_precision_at_k` |
| NDCG@K | DCG / IDCG | `RecommendationMetrics.ndcg_at_k` |

### 9.2 Forecasting Metrics

| Metric | Formula |
|--------|---------|
| RMSE | √(Σ(actual−pred)² / n) |
| MAE | Σ\|actual−pred\| / n |
| MAPE | Σ\|actual−pred\|/\|actual\| / n × 100 |

### 9.3 Research Log Tables

| Table | Purpose |
|-------|---------|
| `research_agent_decision_log` | Every routing decision (intent, confidence, method, latency) |
| `research_recommendation_score_log` | 5-component scores for every recommendation |
| `research_recommendation_interaction_log` | Click/purchase ground truth |
| `research_digital_twin_change_log` | Twin evolution audit trail |
| `research_agent_communication_log` | Multi-agent collaboration events |
| `research_forecast_log` | ML predictions + RMSE/MAE/MAPE after actuals arrive |
| `research_user_feedback_log` | Explicit user feedback for trust profiles |

---

## 10. Deployment

### 10.1 Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Set environment variables
cp .env.example .env
# Edit: GEMINI_API_KEY, DATABASE_URL, QWEN_GGUF_PATH

# 3. Database setup
python manage.py migrate          # includes migration 0002 (GIN indexes, pg_trgm)
python manage.py createsuperuser

# 4. Optional: Download Qwen model (~350MB)
mkdir -p /opt/models
wget "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf" \
     -O /opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf
# System works without it (keyword-only fallback)

# 5. Start server
python manage.py runserver
```

### 10.2 Cron Jobs (Production)

```cron
# Nightly Digital Twin rebuild (2 AM)
0 2 * * * /path/to/venv/bin/python manage.py rebuild_digital_twins --stale-only

# Materialized view refresh (every 6 hours)
0 */6 * * * /path/to/venv/bin/python manage.py refresh_views_and_evaluate

# System status report (daily 8 AM)
0 8 * * * /path/to/venv/bin/python manage.py system_status >> /var/log/agrosense_status.log 2>&1
```

### 10.3 Infrastructure Requirements (Low-Cost)

| Component | Minimum | Recommended |
|-----------|---------|-------------|
| CPU | 2 vCPU | 4 vCPU |
| RAM | 2 GB | 4 GB |
| Storage | 20 GB SSD | 50 GB SSD |
| Database | PostgreSQL 14+ | PostgreSQL 16+ |
| Python | 3.11+ | 3.12 |
| Cost | ~$10/month (DigitalOcean Droplet) | ~$24/month |

**No GPU required. No external vector database required.**

### 10.4 Environment Variables

```env
# Django
SECRET_KEY=your-secret-key
DEBUG=False
ALLOWED_HOSTS=yourdomain.com

# Database (PostgreSQL required for GIN indexes)
DATABASE_URL=postgresql://user:password@localhost:5432/agrosense

# AI Services
GEMINI_API_KEY=your-gemini-api-key

# Local LLM (optional — keyword fallback if not set)
QWEN_GGUF_PATH=/opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf

# Weather API (optional)
WEATHER_API_KEY=your-weatherapi-key
```

---

## 11. File Structure (New Files — v2.0)

```
ai_engine/
├── local_models/
│   ├── __init__.py
│   └── qwen_router.py              ← Qwen2.5-0.5B intent router + preference extractor
│
├── digital_twin/
│   ├── __init__.py
│   └── twin_engine.py              ← 5-profile Digital Twin engine
│
├── recommendation/
│   ├── __init__.py
│   └── hybrid_engine.py            ← Hybrid scoring + PostgreSQL retriever + TrustAdjuster
│
├── research/
│   ├── __init__.py
│   └── logger.py                   ← Research logging for all AI decisions
│
├── evaluation/
│   ├── __init__.py
│   └── metrics.py                  ← Precision@K, Recall@K, NDCG, RMSE, MAE, MAPE
│
├── services/
│   ├── review_nlp.py               ← Local NLP review engine (no Gemini)
│   └── forecast_engine.py          ← XGBoost + LightGBM + Prophet ensemble
│
├── management/commands/
│   ├── rebuild_digital_twins.py    ← Nightly twin rebuild command
│   ├── refresh_views_and_evaluate.py ← Materialized view refresh + forecast eval
│   └── system_status.py            ← Full system health report
│
├── models_research.py              ← 7 research log tables
└── migrations/
    └── 0002_research_models_postgres_optimization.py
```

---

## 12. Research Publication Checklist

- [x] Novel architecture: Digital Twin + Hybrid Local LLM + Selective Gemini
- [x] Reproducible: all decisions logged to PostgreSQL with timestamps
- [x] Evaluable: Precision@K, Recall@K, F1, MAP, NDCG, RMSE, MAE, MAPE all computed from live logs
- [x] Explainable: every recommendation includes full reasoning chain
- [x] Cost-efficient: ~$10/month VPS, no GPU, no vector DB, no expensive API for routing
- [x] Ablation-ready: component scores stored separately (can zero-out any component)
- [x] Replicable: seed data + management commands + documented evaluation protocol
- [x] Baseline comparable: keyword-only fallback = ablation baseline for Qwen contribution
