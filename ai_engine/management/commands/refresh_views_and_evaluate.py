"""
ai_engine/management/commands/refresh_views_and_evaluate.py
=============================================================
Management command: Refresh PostgreSQL materialized views + evaluate forecasts.

Usage:
    python manage.py refresh_views_and_evaluate
    python manage.py refresh_views_and_evaluate --skip-forecasts
    python manage.py refresh_views_and_evaluate --k 10

Designed to run every 6 hours via cron:
    0 */6 * * * /path/to/venv/bin/python manage.py refresh_views_and_evaluate
"""
from __future__ import annotations

import time

from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Refresh PostgreSQL materialized views and evaluate pending forecasts."

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-forecasts",
            action="store_true",
            default=False,
            help="Skip forecast evaluation step.",
        )
        parser.add_argument(
            "--k",
            type=int,
            default=5,
            help="K for recommendation metric evaluation (default: 5).",
        )

    def handle(self, *args, **options):
        skip_forecasts = options["skip_forecasts"]
        k = options["k"]

        # ── 1. Refresh materialized view ──────────────────────────────────────
        self.stdout.write("Refreshing mv_product_popularity ...")
        t0 = time.perf_counter()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "REFRESH MATERIALIZED VIEW CONCURRENTLY mv_product_popularity;"
                )
            elapsed = round(time.perf_counter() - t0, 2)
            self.stdout.write(
                self.style.SUCCESS(f"  ✅ Materialized view refreshed in {elapsed}s")
            )
        except Exception as exc:
            self.stdout.write(self.style.WARNING(f"  ⚠️  View refresh skipped: {exc}"))

        # ── 2. Evaluate pending forecasts ─────────────────────────────────────
        if not skip_forecasts:
            self.stdout.write("Evaluating pending forecast accuracy ...")
            try:
                from ai_engine.models_research import ForecastLog
                from django.utils import timezone
                from datetime import timedelta

                # Find forecasts whose horizon has passed but not yet evaluated
                cutoff = timezone.now() - timedelta(days=1)
                pending = ForecastLog.objects.filter(
                    actual_value__isnull=True,
                    created_at__lt=cutoff,
                    evaluated_at__isnull=True,
                )
                self.stdout.write(f"  Found {pending.count()} pending forecasts to evaluate.")
                # Note: actual_value must be filled by external data pipeline.
                # This command only triggers compute_errors() if actual_value already set.
                evaluated = 0
                for forecast in ForecastLog.objects.filter(
                    actual_value__isnull=False,
                    evaluated_at__isnull=True,
                ):
                    forecast.compute_errors()
                    evaluated += 1
                self.stdout.write(
                    self.style.SUCCESS(f"  ✅ Computed errors for {evaluated} forecasts.")
                )
            except Exception as exc:
                self.stdout.write(self.style.WARNING(f"  ⚠️  Forecast evaluation skipped: {exc}"))

        # ── 3. Print system-wide evaluation summary ───────────────────────────
        self.stdout.write("\n📊 System Evaluation Summary")
        try:
            from ai_engine.evaluation.metrics import EvaluationFramework
            forecast_metrics = EvaluationFramework.compute_forecasting_metrics()
            if forecast_metrics and "rmse" in forecast_metrics:
                self.stdout.write(
                    f"  Forecasting → RMSE: {forecast_metrics['rmse']:.3f} | "
                    f"MAE: {forecast_metrics['mae']:.3f} | "
                    f"MAPE: {forecast_metrics['mape']:.1f}%"
                )
            else:
                self.stdout.write("  Forecasting → No evaluated forecasts yet.")
        except Exception as exc:
            self.stdout.write(f"  Metrics error: {exc}")

        self.stdout.write(self.style.SUCCESS("\n✅ Done."))
