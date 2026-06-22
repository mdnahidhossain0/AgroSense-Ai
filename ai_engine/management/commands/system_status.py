"""
ai_engine/management/commands/system_status.py
================================================
Management command: Print full system health and research evaluation report.

Usage:
    python manage.py system_status
    python manage.py system_status --user-id 42
"""
from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Print system health, Qwen router status, and research evaluation report."

    def add_arguments(self, parser):
        parser.add_argument("--user-id", type=int, default=None)

    def handle(self, *args, **options):
        user_id = options["user_id"]

        self.stdout.write("\n" + "═" * 60)
        self.stdout.write("  AgroSense AI v2 — System Status Report")
        self.stdout.write("═" * 60)

        # ── Qwen Router ───────────────────────────────────────────────────────
        self.stdout.write("\n🤖 Local Intelligence Layer (Qwen2.5-0.5B)")
        try:
            from ai_engine.local_models.qwen_router import qwen_router
            status = qwen_router.get_status()
            model_ok = status.get("model_loaded", False)
            icon = "✅" if model_ok else "⚠️ "
            self.stdout.write(
                f"  {icon} Model loaded: {model_ok} "
                f"{'(GGUF inference active)' if model_ok else '(keyword-only fallback)'}"
            )
            if status.get("model_error"):
                self.stdout.write(f"     Error: {status['model_error']}")
            self.stdout.write(
                f"  📍 Model path: {status.get('model_path', 'not set')}"
            )
            self.stdout.write(
                f"  🎯 Gemini escalation threshold: {status.get('gemini_threshold', 0.60)}"
            )
        except Exception as exc:
            self.stdout.write(f"  ❌ Qwen router error: {exc}")

        # ── Digital Twin Stats ─────────────────────────────────────────────────
        self.stdout.write("\n🧬 Digital Twin Engine")
        try:
            from ai_engine.models import DigitalTwin
            from django.utils import timezone
            from datetime import timedelta

            total = DigitalTwin.objects.count()
            stale = DigitalTwin.objects.filter(
                last_updated__lt=timezone.now() - timedelta(hours=24)
            ).count()
            self.stdout.write(f"  Total twins: {total}")
            self.stdout.write(f"  Stale (>24h): {stale}")
            if total > 0:
                with_profile = DigitalTwin.objects.exclude(ai_profile={}).exclude(ai_profile__isnull=True).count()
                self.stdout.write(f"  With full profile: {with_profile} ({round(with_profile/total*100)}%)")
        except Exception as exc:
            self.stdout.write(f"  ❌ Error: {exc}")

        # ── Research Logs ─────────────────────────────────────────────────────
        self.stdout.write("\n📋 Research Logging")
        try:
            from ai_engine.models_research import (
                AgentDecisionLog, RecommendationScoreLog,
                RecommendationInteractionLog, ForecastLog,
            )
            self.stdout.write(f"  Agent decisions logged: {AgentDecisionLog.objects.count()}")
            self.stdout.write(f"  Recommendation scores: {RecommendationScoreLog.objects.count()}")
            self.stdout.write(f"  Interactions tracked: {RecommendationInteractionLog.objects.count()}")
            self.stdout.write(f"  Forecasts logged: {ForecastLog.objects.count()}")

            # Routing method breakdown
            from django.db.models import Count
            methods = (
                AgentDecisionLog.objects
                .values("routing_method")
                .annotate(count=Count("id"))
                .order_by("-count")
            )
            if methods:
                self.stdout.write("  Routing method distribution:")
                for m in methods:
                    self.stdout.write(f"    {m['routing_method']:15s}: {m['count']}")
        except Exception as exc:
            self.stdout.write(f"  ❌ Error: {exc}")

        # ── Forecasting Metrics ───────────────────────────────────────────────
        self.stdout.write("\n📈 Forecasting Evaluation")
        try:
            from ai_engine.evaluation.metrics import EvaluationFramework
            fm = EvaluationFramework.compute_forecasting_metrics()
            if fm and "rmse" in fm:
                self.stdout.write(f"  RMSE:  {fm['rmse']:.4f}")
                self.stdout.write(f"  MAE:   {fm['mae']:.4f}")
                self.stdout.write(f"  MAPE:  {fm['mape']:.2f}%")
                self.stdout.write(f"  n:     {fm['sample_count']}")
            else:
                self.stdout.write("  No evaluated forecasts yet.")
        except Exception as exc:
            self.stdout.write(f"  ❌ Error: {exc}")

        # ── Per-user report ───────────────────────────────────────────────────
        if user_id:
            self.stdout.write(f"\n👤 User {user_id} Evaluation")
            try:
                from ai_engine.evaluation.metrics import EvaluationFramework
                report = EvaluationFramework.full_system_report(user_id=user_id, k=5)
                rec = report.get("recommendation_metrics", {})
                twin = report.get("twin_metrics", {})

                self.stdout.write(f"  Precision@5:  {rec.get('precision@5', 0):.4f}")
                self.stdout.write(f"  Recall@5:     {rec.get('recall@5', 0):.4f}")
                self.stdout.write(f"  NDCG@5:       {rec.get('ndcg@5', 0):.4f}")
                self.stdout.write(f"  MAP@5:        {rec.get('map@5', 0):.4f}")
                self.stdout.write(f"  Acceptance:   {rec.get('acceptance_rate', 0):.2%}")
                self.stdout.write(f"  Pref Accuracy:{twin.get('preference_prediction_accuracy', 0):.4f}")
                self.stdout.write(f"  Adaptation:   {twin.get('adaptation_accuracy', 0):.4f}")
            except Exception as exc:
                self.stdout.write(f"  ❌ Error: {exc}")

        # ── PostgreSQL ────────────────────────────────────────────────────────
        self.stdout.write("\n🐘 PostgreSQL")
        try:
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_type = 'BASE TABLE';"
                )
                table_count = cursor.fetchone()[0]

                cursor.execute(
                    "SELECT relname FROM pg_matviews "
                    "WHERE matviewname = 'mv_product_popularity';"
                )
                mv_exists = bool(cursor.fetchone())

                cursor.execute(
                    "SELECT installed_version FROM pg_available_extensions "
                    "WHERE name = 'pg_trgm';"
                )
                row = cursor.fetchone()
                trgm_installed = bool(row and row[0])

            self.stdout.write(f"  Tables: {table_count}")
            icon = "✅" if mv_exists else "⚠️ "
            self.stdout.write(f"  {icon} mv_product_popularity: {'exists' if mv_exists else 'not created yet'}")
            icon = "✅" if trgm_installed else "⚠️ "
            self.stdout.write(f"  {icon} pg_trgm extension: {'installed' if trgm_installed else 'not installed'}")
        except Exception as exc:
            self.stdout.write(f"  ⚠️  PostgreSQL check skipped: {exc}")

        self.stdout.write("\n" + "═" * 60 + "\n")
