"""
Migration 0002: Research models + Digital Twin v2 + PostgreSQL optimization

Adds:
  - AgentDecisionLog          — every Qwen/Gemini routing decision
  - RecommendationScoreLog    — 5-component hybrid scores for evaluation
  - RecommendationInteractionLog — click/purchase ground truth
  - DigitalTwinChangeLog      — twin evolution audit trail
  - AgentCommunicationLog     — multi-agent collaboration audit
  - ForecastLog               — ML forecast outputs with RMSE/MAE/MAPE
  - UserFeedbackLog           — explicit user feedback for trust profiles

  - DigitalTwin new fields:
      disease_history, total_spent_bdt, avg_order_value

  - PostgreSQL performance:
      GIN indexes for full-text search
      pg_trgm extension for trigram search
      Materialized view for product popularity ranking
"""
from __future__ import annotations

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("ai_engine", "0001_initial"),
    ]

    operations = [
        # ── DigitalTwin v2 fields ──────────────────────────────────────────────
        migrations.AddField(
            model_name="digitaltwin",
            name="disease_history",
            field=models.JSONField(default=list, blank=True),
        ),
        migrations.AddField(
            model_name="digitaltwin",
            name="total_spent_bdt",
            field=models.FloatField(default=0.0),
        ),
        migrations.AddField(
            model_name="digitaltwin",
            name="avg_order_value",
            field=models.FloatField(default=0.0),
        ),
        migrations.AddField(
            model_name="digitaltwin",
            name="purchase_frequency",
            field=models.CharField(max_length=30, blank=True, default="occasional"),
        ),

        # ── AgentDecisionLog ───────────────────────────────────────────────────
        migrations.CreateModel(
            name="AgentDecisionLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("user_id", models.IntegerField(db_index=True)),
                ("query_text", models.CharField(max_length=500)),
                ("intent", models.CharField(max_length=60, db_index=True)),
                ("agent_type", models.CharField(max_length=80, db_index=True)),
                ("confidence", models.FloatField(default=0.0)),
                ("routing_method", models.CharField(max_length=20, choices=[
                    ("fast_path", "Fast Path (Keywords)"),
                    ("llm", "Local LLM (Qwen)"),
                    ("fallback", "Fallback (Default)"),
                    ("gemini", "Gemini (Escalated)"),
                ])),
                ("latency_ms", models.FloatField(default=0.0)),
                ("needs_gemini", models.BooleanField(default=False)),
                ("entities", models.JSONField(default=list)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_agent_decision_log"},
        ),
        migrations.AddIndex(
            model_name="agentdecisionlog",
            index=models.Index(fields=["user_id", "created_at"],
                               name="ai_engine_adl_user_time"),
        ),
        migrations.AddIndex(
            model_name="agentdecisionlog",
            index=models.Index(fields=["intent", "created_at"],
                               name="ai_engine_adl_intent_time"),
        ),
        migrations.AddIndex(
            model_name="agentdecisionlog",
            index=models.Index(fields=["routing_method", "confidence"],
                               name="ai_engine_adl_method_conf"),
        ),

        # ── RecommendationScoreLog ─────────────────────────────────────────────
        migrations.CreateModel(
            name="RecommendationScoreLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("user_id", models.IntegerField(db_index=True)),
                ("product_id", models.IntegerField(db_index=True)),
                ("final_score", models.FloatField(default=0.0)),
                ("trust_adjusted_score", models.FloatField(default=0.0)),
                ("confidence", models.FloatField(default=0.0)),
                ("user_preference_score", models.FloatField(default=0.0)),
                ("behavioral_similarity", models.FloatField(default=0.0)),
                ("product_quality_score", models.FloatField(default=0.0)),
                ("popularity_score", models.FloatField(default=0.0)),
                ("seasonal_score", models.FloatField(default=0.0)),
                ("reasoning_chain", models.JSONField(default=list)),
                ("matched_signals", models.JSONField(default=list)),
                ("was_clicked", models.BooleanField(null=True, blank=True)),
                ("led_to_purchase", models.BooleanField(null=True, blank=True)),
                ("user_rating", models.SmallIntegerField(null=True, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_recommendation_score_log"},
        ),
        migrations.AddIndex(
            model_name="recommendationscorelog",
            index=models.Index(fields=["user_id", "created_at"],
                               name="ai_engine_rsl_user_time"),
        ),
        migrations.AddIndex(
            model_name="recommendationscorelog",
            index=models.Index(fields=["product_id", "final_score"],
                               name="ai_engine_rsl_product_score"),
        ),

        # ── RecommendationInteractionLog ───────────────────────────────────────
        migrations.CreateModel(
            name="RecommendationInteractionLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("user_id", models.IntegerField(db_index=True)),
                ("product_id", models.IntegerField(db_index=True)),
                ("action", models.CharField(max_length=20, db_index=True, choices=[
                    ("viewed", "Viewed"), ("clicked", "Clicked"),
                    ("purchased", "Purchased"), ("rejected", "Rejected / Ignored"),
                ])),
                ("session_id", models.IntegerField(null=True, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_recommendation_interaction_log"},
        ),

        # ── DigitalTwinChangeLog ───────────────────────────────────────────────
        migrations.CreateModel(
            name="DigitalTwinChangeLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("user_id", models.IntegerField(db_index=True)),
                ("profile_summary", models.JSONField(default=dict)),
                ("reason", models.CharField(max_length=40, default="full_rebuild", db_index=True,
                    choices=[
                        ("full_rebuild", "Full Rebuild (post-order)"),
                        ("lightweight_update", "Lightweight Update (post-message)"),
                        ("manual_refresh", "Manual Refresh"),
                        ("scheduled_refresh", "Scheduled Refresh"),
                    ])),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_digital_twin_change_log"},
        ),

        # ── AgentCommunicationLog ──────────────────────────────────────────────
        migrations.CreateModel(
            name="AgentCommunicationLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("from_agent", models.CharField(max_length=80, db_index=True)),
                ("to_agent", models.CharField(max_length=80, db_index=True)),
                ("message_type", models.CharField(max_length=80)),
                ("payload_summary", models.JSONField(default=dict)),
                ("user_id", models.IntegerField(null=True, blank=True, db_index=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_agent_communication_log"},
        ),

        # ── ForecastLog ────────────────────────────────────────────────────────
        migrations.CreateModel(
            name="ForecastLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("model_name", models.CharField(max_length=20, choices=[
                    ("xgboost", "XGBoost"), ("lightgbm", "LightGBM"),
                    ("prophet", "Prophet"), ("ensemble", "Ensemble"),
                ])),
                ("product_id", models.IntegerField(null=True, blank=True, db_index=True)),
                ("merchant_id", models.IntegerField(null=True, blank=True, db_index=True)),
                ("forecast_horizon_days", models.IntegerField(default=30)),
                ("predicted_value", models.FloatField()),
                ("confidence_interval", models.JSONField(default=dict)),
                ("actual_value", models.FloatField(null=True, blank=True)),
                ("rmse", models.FloatField(null=True, blank=True)),
                ("mae", models.FloatField(null=True, blank=True)),
                ("mape", models.FloatField(null=True, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("evaluated_at", models.DateTimeField(null=True, blank=True)),
            ],
            options={"db_table": "research_forecast_log"},
        ),

        # ── UserFeedbackLog ────────────────────────────────────────────────────
        migrations.CreateModel(
            name="UserFeedbackLog",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True)),
                ("user_id", models.IntegerField(db_index=True)),
                ("feedback_type", models.CharField(max_length=40, db_index=True, choices=[
                    ("recommendation_helpful", "Recommendation Helpful"),
                    ("recommendation_unhelpful", "Recommendation Unhelpful"),
                    ("product_review", "Product Review"),
                    ("chat_helpful", "Chat Response Helpful"),
                    ("chat_unhelpful", "Chat Response Unhelpful"),
                ])),
                ("target_id", models.IntegerField(null=True, blank=True)),
                ("rating", models.SmallIntegerField()),
                ("comment", models.CharField(max_length=500, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={"db_table": "research_user_feedback_log"},
        ),

        # ── PostgreSQL Performance: GIN + Trigram ─────────────────────────────
        # Enable pg_trgm extension for trigram search
        migrations.RunSQL(
            sql="""
                CREATE EXTENSION IF NOT EXISTS pg_trgm;
                CREATE EXTENSION IF NOT EXISTS unaccent;
            """,
            reverse_sql="SELECT 1;",  # extensions not dropped on reverse
        ),

        # GIN index for full-text search on marketplace_product
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    IF EXISTS (SELECT FROM information_schema.tables
                               WHERE table_name = 'marketplace_product') THEN

                        -- Full-text search vector index (GIN)
                        CREATE INDEX CONCURRENTLY IF NOT EXISTS
                            idx_product_fts_gin
                        ON marketplace_product
                        USING GIN (to_tsvector('english', name || ' ' || COALESCE(description, '')));

                        -- Trigram index for fuzzy name search
                        CREATE INDEX CONCURRENTLY IF NOT EXISTS
                            idx_product_name_trgm
                        ON marketplace_product
                        USING GIN (name gin_trgm_ops);

                        -- Composite index for category + active + rating queries
                        CREATE INDEX CONCURRENTLY IF NOT EXISTS
                            idx_product_cat_active_rating
                        ON marketplace_product (category_id, is_active, rating DESC);

                        -- suitable_crops trigram index (for crop-aware search)
                        CREATE INDEX CONCURRENTLY IF NOT EXISTS
                            idx_product_crops_trgm
                        ON marketplace_product
                        USING GIN (suitable_crops gin_trgm_ops);

                    END IF;
                END $$;
            """,
            reverse_sql="""
                DROP INDEX IF EXISTS idx_product_fts_gin;
                DROP INDEX IF EXISTS idx_product_name_trgm;
                DROP INDEX IF EXISTS idx_product_cat_active_rating;
                DROP INDEX IF EXISTS idx_product_crops_trgm;
            """,
        ),

        # Materialized view: product popularity ranking (refreshed on schedule)
        migrations.RunSQL(
            sql="""
                DO $$
                BEGIN
                    IF EXISTS (SELECT FROM information_schema.tables
                               WHERE table_name = 'marketplace_product') THEN

                        CREATE MATERIALIZED VIEW IF NOT EXISTS mv_product_popularity AS
                        SELECT
                            p.id                                         AS product_id,
                            p.name,
                            p.category_id,
                            p.rating,
                            p.review_count,
                            p.badge,
                            COALESCE(sales.units_30d, 0)                 AS units_sold_30d,
                            COALESCE(sales.revenue_30d, 0.0)             AS revenue_30d,
                            COALESCE(sales.units_7d, 0)                  AS units_sold_7d,
                            -- Composite popularity score
                            (
                                (p.rating / 5.0) * 0.30
                                + LEAST(COALESCE(sales.units_30d, 0) / 100.0, 1.0) * 0.40
                                + LEAST(p.review_count / 200.0, 1.0) * 0.30
                            ) AS popularity_score
                        FROM marketplace_product p
                        LEFT JOIN LATERAL (
                            SELECT
                                SUM(oi.quantity) FILTER (WHERE o.created_at >= NOW() - INTERVAL '30 days') AS units_30d,
                                SUM(oi.product_price_snapshot * oi.quantity) FILTER (WHERE o.created_at >= NOW() - INTERVAL '30 days') AS revenue_30d,
                                SUM(oi.quantity) FILTER (WHERE o.created_at >= NOW() - INTERVAL '7 days') AS units_7d
                            FROM orders_orderitem oi
                            JOIN orders_order o ON o.id = oi.order_id
                            WHERE oi.product_id = p.id
                        ) sales ON TRUE
                        WHERE p.is_active = TRUE
                        ORDER BY popularity_score DESC;

                        CREATE UNIQUE INDEX IF NOT EXISTS
                            idx_mv_product_popularity_product_id
                        ON mv_product_popularity (product_id);

                    END IF;
                END $$;
            """,
            reverse_sql="DROP MATERIALIZED VIEW IF EXISTS mv_product_popularity;",
        ),

        # Research table GIN indexes for JSON fields
        migrations.RunSQL(
            sql="""
                CREATE INDEX CONCURRENTLY IF NOT EXISTS
                    idx_rsl_reasoning_chain_gin
                ON research_recommendation_score_log
                USING GIN (reasoning_chain);

                CREATE INDEX CONCURRENTLY IF NOT EXISTS
                    idx_twin_profile_summary_gin
                ON research_digital_twin_change_log
                USING GIN (profile_summary);
            """,
            reverse_sql="""
                DROP INDEX IF EXISTS idx_rsl_reasoning_chain_gin;
                DROP INDEX IF EXISTS idx_twin_profile_summary_gin;
            """,
        ),
    ]
