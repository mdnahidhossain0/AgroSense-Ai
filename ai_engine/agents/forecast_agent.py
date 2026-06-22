"""
ai_engine/agents/forecast_agent.py (REDESIGNED)
=================================================
Forecast Agent — ML-Powered, Gemini Only Explains

Workflow:
  1. Collect historical sales from PostgreSQL
  2. Run EnsembleForecaster (XGBoost + LightGBM + Prophet) locally
  3. Generate confidence intervals and seasonal signals
  4. Gemini provides NATURAL LANGUAGE EXPLANATION only (not the forecast itself)
  5. Log forecast to research store for RMSE/MAE/MAPE evaluation

Key change from v1:
  - Gemini NO LONGER generates forecasts
  - All quantitative forecasting is done by ML models
  - Gemini only converts ML output to readable narrative
"""
from __future__ import annotations

import json
import logging

from ai_engine.agents.orchestrator import AgentResponse

logger = logging.getLogger(__name__)


class ForecastAgent:
    """
    ML-driven demand and revenue forecasting agent.

    Research contribution:
      "Hybrid ML Forecasting for Agri-Commerce Demand Intelligence"
      Models: XGBoost (short-term), LightGBM (medium-term), Prophet (seasonal)
    """

    def handle(self, user, query: str, context: dict = None) -> AgentResponse:
        context = context or {}
        is_merchant = hasattr(user, "account") and user.account.is_merchant

        # Step 1: Collect historical sales data
        if is_merchant:
            merchant_account = user.account
            historical_data = self._get_merchant_history(merchant_account)
        else:
            historical_data = self._get_platform_trends()

        # Step 2: Run ML ensemble forecast (no Gemini here)
        from ai_engine.services.forecast_engine import ensemble_forecaster
        category = historical_data.get("primary_category", "general")
        monthly_sales = historical_data.get("monthly_sales", [])

        forecast_result = ensemble_forecaster.forecast_demand(
            historical_sales=monthly_sales,
            category=category,
            horizon_days=30,
        )

        # Step 3: Build data context for Gemini explanation
        explanation_context = {
            "query": query,
            "is_merchant": is_merchant,
            "category": category,
            "forecast": forecast_result,
            "historical_summary": {
                "months_analyzed": len(monthly_sales),
                "recent_monthly": monthly_sales[-3:] if len(monthly_sales) >= 3 else monthly_sales,
            },
        }

        # Step 4: Gemini explains the ML forecast in natural language
        from ai_engine.services.gemini_service import gemini_service
        from ai_engine.services.prompt_manager import PromptManager

        explanation_prompt = f"""User question: "{query}"

ML Forecast Results (do NOT change these numbers):
- Predicted demand (next 30 days): {forecast_result.get('predicted_demand_units', 0):.1f} units
- Predicted monthly revenue: ৳{forecast_result.get('predicted_monthly_revenue', 0):,.0f}
- Confidence interval: {forecast_result.get('confidence_interval', {})}
- Ensemble confidence: {forecast_result.get('ensemble_confidence', 0):.0%}
- Seasonal factor: {forecast_result.get('seasonal_factor', 1.0):.2f}x
- Seasonal direction: {forecast_result.get('seasonal_direction', 'flat')}
- Calendar signal: {json.dumps(forecast_result.get('calendar_signal', {}))}
- Models used: XGBoost + LightGBM + Prophet ensemble
- Months of data analyzed: {len(monthly_sales)}

Recent sales history (last 3 months):
{json.dumps(monthly_sales[-3:] if len(monthly_sales) >= 3 else monthly_sales, indent=2)}

Write a clear, actionable forecast explanation for {'a merchant' if is_merchant else 'a farmer/buyer'}.
Include:
1. The specific forecast numbers (from above, do not change them)
2. What seasonal factors are driving demand
3. Inventory or purchase planning recommendations
4. Confidence level and what it means
5. One specific action they should take now

Format with headers. Keep it practical for Bangladesh agriculture."""

        text = gemini_service.generate(
            prompt=explanation_prompt,
            system_prompt=PromptManager.FORECAST_SYSTEM,
            temperature=0.3,
            agent_type="forecast_agent",
        )

        if not text:
            text = self._fallback_text(forecast_result, is_merchant)

        # Step 5: Research log
        try:
            from ai_engine.research.logger import ResearchLogger
            ResearchLogger.log_forecast(
                model_name="ensemble",
                product_id=None,
                merchant_id=user.account.pk if is_merchant else None,
                forecast_horizon_days=30,
                predicted_value=float(forecast_result.get("predicted_demand_units", 0)),
                confidence_interval=forecast_result.get("confidence_interval", {}),
            )
        except Exception:
            pass

        return AgentResponse(
            text=text,
            agent_type="forecast_agent",
            metadata={
                "forecast": forecast_result,
                "historical_months": len(monthly_sales),
                "gemini_explained": True,
                "gemini_forecasted": False,  # explicit: Gemini only explains
            },
        )

    @staticmethod
    def _get_merchant_history(merchant_account) -> dict:
        """Collect merchant sales history from PostgreSQL."""
        try:
            from orders.models import Order, OrderItem
            from django.db.models import Sum, F, ExpressionWrapper, DecimalField
            from django.db.models.functions import TruncMonth
            from django.utils import timezone
            from datetime import timedelta

            cutoff = timezone.now() - timedelta(days=180)
            revenue_expr = ExpressionWrapper(
                F("product_price_snapshot") * F("quantity"),
                output_field=DecimalField()
            )

            monthly = list(
                OrderItem.objects
                .filter(order__merchant=merchant_account, order__created_at__gte=cutoff,
                        order__status__in=[Order.STATUS_DELIVERED, Order.STATUS_COMPLETED])
                .annotate(month=TruncMonth("order__created_at"))
                .values("month", "product_name_snapshot")
                .annotate(units=Sum("quantity"), revenue=Sum(revenue_expr))
                .order_by("month")
            )
            for m in monthly:
                m["revenue"] = float(m.get("revenue") or 0)
                m["month"] = m["month"].strftime("%Y-%m") if m.get("month") else ""

            # Infer primary category
            primary_cat = "general"
            try:
                from marketplace.models import Product
                products = Product.objects.filter(
                    merchant=merchant_account, is_active=True
                ).select_related("category").values_list("category__name", flat=True)
                cats = list(set(products))
                if cats:
                    primary_cat = cats[0].lower()
            except Exception:
                pass

            return {"monthly_sales": monthly, "primary_category": primary_cat}
        except Exception as exc:
            logger.error("ForecastAgent._get_merchant_history: %s", exc)
            return {"monthly_sales": [], "primary_category": "general"}

    @staticmethod
    def _get_platform_trends() -> dict:
        """Collect platform-wide sales trends."""
        try:
            from orders.models import Order, OrderItem
            from django.db.models import Sum, F, ExpressionWrapper, DecimalField, Count
            from django.db.models.functions import TruncMonth
            from django.utils import timezone
            from datetime import timedelta

            cutoff = timezone.now() - timedelta(days=180)
            revenue_expr = ExpressionWrapper(
                F("product_price_snapshot") * F("quantity"), output_field=DecimalField()
            )

            monthly = list(
                OrderItem.objects
                .filter(order__created_at__gte=cutoff,
                        order__status__in=[Order.STATUS_DELIVERED, Order.STATUS_COMPLETED])
                .annotate(month=TruncMonth("order__created_at"))
                .values("month")
                .annotate(units=Sum("quantity"), revenue=Sum(revenue_expr),
                          orders=Count("order", distinct=True))
                .order_by("month")
            )
            for m in monthly:
                m["revenue"] = float(m.get("revenue") or 0)
                m["month"] = m["month"].strftime("%Y-%m") if m.get("month") else ""

            return {"monthly_sales": monthly, "primary_category": "general"}
        except Exception as exc:
            logger.error("ForecastAgent._get_platform_trends: %s", exc)
            return {"monthly_sales": [], "primary_category": "general"}

    @staticmethod
    def _fallback_text(forecast: dict, is_merchant: bool) -> str:
        """Generate fallback text when Gemini is unavailable."""
        units = forecast.get("predicted_demand_units", 0)
        revenue = forecast.get("predicted_monthly_revenue", 0)
        confidence = forecast.get("ensemble_confidence", 0)
        signal = forecast.get("calendar_signal", {})

        if is_merchant:
            return (
                f"## 📊 Demand Forecast (Next 30 Days)\n\n"
                f"**Predicted demand:** {units:.0f} units\n"
                f"**Predicted revenue:** ৳{revenue:,.0f}\n"
                f"**Model confidence:** {confidence:.0%}\n"
                f"**Seasonal signal:** {signal.get('signal', 'normal').title()}\n\n"
                f"*Forecast generated by XGBoost + LightGBM + Prophet ensemble.*"
            )
        return (
            f"## 📈 Market Trend (Next 30 Days)\n\n"
            f"**Expected demand:** {units:.0f} units platform-wide\n"
            f"**Seasonal outlook:** {signal.get('signal', 'normal').title()}\n"
            f"**Confidence:** {confidence:.0%}\n\n"
            f"*Based on historical sales and Bangladesh agricultural calendar.*"
        )


forecast_agent = ForecastAgent()
