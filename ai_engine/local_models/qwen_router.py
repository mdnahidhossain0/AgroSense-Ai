"""
ai_engine/local_models/qwen_router.py
=======================================
Local Intelligence Layer — Qwen2.5-0.5B-Instruct

Handles ALL routing, classification, and lightweight NLP tasks locally.
- CPU-only deployment
- ≤1 GB RAM via 4-bit GGUF quantization
- Zero external API calls
- Confidence-gated: returns score so orchestrator can decide Gemini escalation

Supported tasks:
  • Intent classification  (route to the right agent)
  • Query rewriting        (improve search recall)
  • Product categorization (fast tag generation)
  • Preference extraction  (update Digital Twin from message)
  • Confidence scoring     (trigger Gemini only when needed)

Usage:
    from ai_engine.local_models.qwen_router import qwen_router
    result = qwen_router.classify_intent("I need fungicide for rice blast")
    # → {"intent": "marketplace_search", "confidence": 0.94, "entities": ["fungicide", "rice blast"]}
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from functools import lru_cache
from typing import Optional

logger = logging.getLogger(__name__)

# ── Intent taxonomy ────────────────────────────────────────────────────────────
INTENT_LABELS = [
    "marketplace_search",    # looking for products to buy
    "product_comparison",    # comparing two or more products
    "review_analysis",       # asking about reviews or ratings
    "recommendation",        # wants personalized suggestions
    "merchant_analytics",    # merchant asking about their sales
    "merchant_forecast",     # merchant asking about demand forecasts
    "disease_query",         # crop/plant disease questions
    "nutrition_query",       # food, diet, health-through-food
    "crop_advisory",         # cultivation, farming, agronomy
    "general_chat",          # anything else
]

# ── Keyword-based fast-path signals ───────────────────────────────────────────
# These patterns allow sub-millisecond classification without any model inference.
# They cover the most common queries and are empirically tuned for BD agriculture context.
FAST_PATH_SIGNALS: dict[str, list[str]] = {
    "marketplace_search": [
        "buy", "purchase", "price", "cost", "shop", "order", "available",
        "stock", "where can i find", "sell", "দাম", "কিনতে", "পাওয়া যায়",
        "fertilizer", "pesticide", "fungicide", "herbicide", "seed", "irrigation",
        "urea", "npk", "compost", "spray pump", "organic food", "rice", "vegetable",
    ],
    "product_comparison": [
        "vs", "versus", "compare", "better", "difference between",
        "which is better", "or", "preferred", "pick between",
    ],
    "review_analysis": [
        "review", "rating", "feedback", "experience with", "opinion on",
        "quality of", "is it good", "how is", "star", "রিভিউ",
    ],
    "recommendation": [
        "recommend", "suggest", "what should i", "what do you suggest",
        "best for me", "personalized", "based on my", "for my farm",
        "suitable for", "which should i",
    ],
    "merchant_analytics": [
        "my sales", "my revenue", "my products", "my shop", "my orders",
        "how much did i sell", "top products", "best seller",
    ],
    "merchant_forecast": [
        "forecast", "demand next", "predict sales", "upcoming demand",
        "what will sell", "inventory planning", "future demand",
    ],
    "disease_query": [
        "disease", "blast", "blight", "rust", "wilt", "rot", "symptom",
        "treatment", "leaf spot", "pest", "insect attack", "infected",
        "রোগ", "পোকা", "রোগের চিকিৎসা",
    ],
    "nutrition_query": [
        "nutrition", "diet", "calorie", "protein", "vitamin", "mineral",
        "healthy food", "eat", "food for", "health benefit", "diabetic",
        "weight loss", "পুষ্টি", "খাদ্য",
    ],
    "crop_advisory": [
        "grow", "cultivate", "sow", "plant", "harvest", "soil preparation",
        "irrigation schedule", "fertilizer dose", "when to", "how to grow",
        "চাষ", "আবাদ", "ফসল",
    ],
}

# Minimum keyword hits before fast-path fires (avoids accidental matches)
FAST_PATH_MIN_HITS = 1

# Confidence score when fast-path fires (we're very confident on keyword match)
FAST_PATH_CONFIDENCE = 0.88

# Confidence threshold below which orchestrator escalates to Gemini
GEMINI_ESCALATION_THRESHOLD = 0.60


class QwenRouter:
    """
    Local intent router backed by Qwen2.5-0.5B-Instruct (GGUF, 4-bit quantized).

    Initialization is lazy — the model loads on first call.
    Thread-safe: uses a lock during model loading.
    Falls back to keyword-only classification if the model cannot be loaded.
    """

    _instance: Optional["QwenRouter"] = None
    _lock = threading.Lock()

    def __init__(self):
        self._model = None
        self._model_lock = threading.Lock()
        self._model_loaded = False
        self._model_error: Optional[str] = None
        self._model_path = os.environ.get(
            "QWEN_GGUF_PATH",
            "/opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf"
        )

    # ── Public API ─────────────────────────────────────────────────────────────

    def classify_intent(self, query: str) -> dict:
        """
        Classify query intent.

        Returns:
            {
                "intent": str,              # one of INTENT_LABELS
                "confidence": float,        # 0.0–1.0
                "entities": list[str],      # extracted keywords
                "needs_gemini": bool,       # True if confidence < threshold
                "method": str,              # "fast_path" | "llm" | "fallback"
                "latency_ms": float,
            }
        """
        t0 = time.perf_counter()

        # 1. Fast-path: keyword signals (sub-millisecond)
        fp = self._fast_path(query)
        if fp:
            fp["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            fp["needs_gemini"] = fp["confidence"] < GEMINI_ESCALATION_THRESHOLD
            logger.debug("QwenRouter fast_path: %s", fp)
            return fp

        # 2. LLM inference (Qwen model)
        llm = self._llm_classify(query)
        llm["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        llm["needs_gemini"] = llm["confidence"] < GEMINI_ESCALATION_THRESHOLD
        logger.debug("QwenRouter llm: %s", llm)
        return llm

    def rewrite_query(self, query: str) -> str:
        """
        Improve a search query for better product retrieval.
        Uses local model if available; falls back to simple normalization.
        """
        if self._model_loaded and self._model:
            try:
                prompt = (
                    f"Rewrite this agricultural product search query to improve search results. "
                    f"Keep it short (max 8 words), focused on product names/types. "
                    f"Query: '{query}'\nRewritten:"
                )
                out = self._run_inference(prompt, max_tokens=32, temperature=0.1)
                rewritten = out.strip().strip('"\'')
                if rewritten and len(rewritten) > 3:
                    return rewritten
            except Exception as exc:
                logger.warning("QwenRouter.rewrite_query error: %s", exc)
        return self._simple_normalize(query)

    def extract_preferences(self, message: str) -> dict:
        """
        Extract user preference signals from a message for Digital Twin update.
        Returns structured preference dict.
        """
        prefs: dict = {
            "crops": [],
            "health_conditions": [],
            "budget_hint": None,
            "product_interests": [],
        }

        # Crop mentions
        crop_keywords = [
            "rice", "wheat", "potato", "tomato", "jute", "mustard", "maize",
            "onion", "garlic", "chili", "brinjal", "cucumber", "mango", "banana",
            "পাট", "ধান", "গম", "আলু", "টমেটো", "পেঁয়াজ"
        ]
        for kw in crop_keywords:
            if kw.lower() in message.lower():
                prefs["crops"].append(kw)

        # Health condition hints
        health_keywords = {
            "diabetic": "diabetes", "diabetes": "diabetes",
            "blood pressure": "hypertension", "heart": "cardiovascular",
            "weight loss": "obesity", "kidney": "kidney_disease",
        }
        for kw, condition in health_keywords.items():
            if kw in message.lower():
                prefs["health_conditions"].append(condition)

        # Budget hints
        budget_patterns = [
            (r"cheap|budget|affordable|low cost|কম দামে", "low"),
            (r"premium|quality|best|উচ্চমানের", "high"),
        ]
        for pattern, budget in budget_patterns:
            if re.search(pattern, message.lower()):
                prefs["budget_hint"] = budget
                break

        return prefs

    def generate_tags(self, product_name: str, description: str) -> list[str]:
        """
        Generate semantic tags for a product (local NLP only).
        Used to enrich product metadata without external API calls.
        """
        text = f"{product_name} {description}".lower()
        tags = set()

        tag_map = {
            "organic": ["organic", "natural", "bio"],
            "fertilizer": ["fertilizer", "urea", "npk", "compost"],
            "fungicide": ["fungicide", "antifungal", "mancozeb"],
            "pesticide": ["pesticide", "insecticide", "herbicide"],
            "seed": ["seed", "seedling", "variety"],
            "irrigation": ["irrigation", "drip", "sprinkler", "pump"],
            "rice": ["rice", "paddy", "aman", "boro", "aus"],
            "vegetable": ["vegetable", "tomato", "brinjal", "okra", "spinach"],
            "diabetic-friendly": ["diabetic", "low sugar", "brown rice", "oats"],
            "high-protein": ["protein", "soybean", "lentil", "chickpea"],
        }

        for tag, keywords in tag_map.items():
            if any(kw in text for kw in keywords):
                tags.add(tag)

        return list(tags)

    # ── Fast-path classifier ───────────────────────────────────────────────────

    def _fast_path(self, query: str) -> Optional[dict]:
        """
        Keyword-based fast classification.
        Returns None if no clear signal found.
        """
        query_lower = query.lower()
        scores: dict[str, int] = {}

        for intent, keywords in FAST_PATH_SIGNALS.items():
            hits = sum(1 for kw in keywords if kw in query_lower)
            if hits >= FAST_PATH_MIN_HITS:
                scores[intent] = hits

        if not scores:
            return None

        best_intent = max(scores, key=scores.get)
        # Normalize confidence: more keyword hits = higher confidence (cap at 0.97)
        raw_hits = scores[best_intent]
        confidence = min(FAST_PATH_CONFIDENCE + raw_hits * 0.02, 0.97)

        entities = self._extract_entities(query_lower)

        return {
            "intent": best_intent,
            "confidence": round(confidence, 3),
            "entities": entities,
            "method": "fast_path",
        }

    # ── LLM inference ─────────────────────────────────────────────────────────

    def _llm_classify(self, query: str) -> dict:
        """
        Use Qwen2.5-0.5B to classify intent.
        Falls back gracefully if model not available.
        """
        self._ensure_model_loaded()

        if self._model_error or not self._model:
            return self._fallback_classify(query)

        prompt = self._build_classification_prompt(query)
        try:
            raw = self._run_inference(prompt, max_tokens=80, temperature=0.0)
            parsed = self._parse_llm_output(raw)
            if parsed:
                parsed["method"] = "llm"
                return parsed
        except Exception as exc:
            logger.warning("QwenRouter LLM inference failed: %s", exc)

        return self._fallback_classify(query)

    def _build_classification_prompt(self, query: str) -> str:
        labels_str = ", ".join(INTENT_LABELS)
        return (
            f"<|im_start|>system\n"
            f"You classify agricultural chatbot queries into intents. "
            f"Valid intents: {labels_str}. "
            f"Respond ONLY with JSON: {{\"intent\": \"<intent>\", \"confidence\": <0.0-1.0>, \"entities\": [\"<entity1>\"]}}"
            f"<|im_end|>\n"
            f"<|im_start|>user\n"
            f"Classify: \"{query}\"\n"
            f"<|im_end|>\n"
            f"<|im_start|>assistant\n"
        )

    def _parse_llm_output(self, raw: str) -> Optional[dict]:
        """Extract JSON from LLM output."""
        try:
            # Strip markdown fences
            clean = re.sub(r"```(?:json)?|```", "", raw).strip()
            # Find first JSON object
            m = re.search(r"\{[^{}]+\}", clean, re.DOTALL)
            if m:
                data = json.loads(m.group())
                intent = data.get("intent", "general_chat")
                if intent not in INTENT_LABELS:
                    intent = "general_chat"
                confidence = float(data.get("confidence", 0.7))
                entities = data.get("entities", [])
                return {
                    "intent": intent,
                    "confidence": round(min(confidence, 1.0), 3),
                    "entities": entities if isinstance(entities, list) else [],
                }
        except Exception:
            pass
        return None

    def _run_inference(self, prompt: str, max_tokens: int = 100, temperature: float = 0.0) -> str:
        """Run Qwen model inference. Returns raw text output."""
        if not self._model:
            return ""
        output = self._model(
            prompt,
            max_tokens=max_tokens,
            temperature=temperature,
            stop=["<|im_end|>", "<|im_start|>"],
            echo=False,
        )
        return output["choices"][0]["text"] if output.get("choices") else ""

    # ── Model loading ──────────────────────────────────────────────────────────

    def _ensure_model_loaded(self):
        """Lazy-load Qwen GGUF model. Thread-safe."""
        if self._model_loaded:
            return
        with self._model_lock:
            if self._model_loaded:
                return
            self._load_model()
            self._model_loaded = True

    def _load_model(self):
        """
        Load Qwen2.5-0.5B-Instruct GGUF via llama-cpp-python.
        CPU-only, 4-bit quantized, ≤1GB RAM.
        """
        model_path = self._model_path
        if not os.path.exists(model_path):
            self._model_error = f"GGUF model not found at {model_path}"
            logger.warning(
                "QwenRouter: Model not found at %s. "
                "Using keyword-only classification. "
                "Download: https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF",
                model_path
            )
            return

        try:
            from llama_cpp import Llama
            logger.info("QwenRouter: Loading Qwen2.5-0.5B from %s ...", model_path)
            t0 = time.perf_counter()
            self._model = Llama(
                model_path=model_path,
                n_ctx=512,           # small context for routing tasks
                n_threads=2,         # 2 CPU threads (low-cost VPS friendly)
                n_gpu_layers=0,      # CPU-only
                verbose=False,
                use_mlock=False,     # don't lock RAM — let OS manage
            )
            elapsed = round(time.perf_counter() - t0, 2)
            logger.info("QwenRouter: Model loaded in %.2fs", elapsed)
        except ImportError:
            self._model_error = "llama_cpp not installed"
            logger.warning(
                "QwenRouter: llama-cpp-python not installed. "
                "Run: pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu"
            )
        except Exception as exc:
            self._model_error = str(exc)
            logger.error("QwenRouter: Model load failed: %s", exc)

    # ── Helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _extract_entities(text: str) -> list[str]:
        """Extract key entity words from query text."""
        stop_words = {
            "i", "me", "my", "we", "you", "the", "a", "an", "is", "are", "was",
            "what", "which", "how", "when", "where", "why", "can", "need", "want",
            "show", "give", "tell", "help", "please", "best", "good", "find",
        }
        words = re.findall(r"\b[a-z]{3,}\b", text.lower())
        return [w for w in words if w not in stop_words][:6]

    @staticmethod
    def _simple_normalize(query: str) -> str:
        """Basic query normalization without model."""
        # Remove filler words
        fillers = ["please", "can you", "could you", "i want", "i need", "show me"]
        q = query.lower()
        for f in fillers:
            q = q.replace(f, "")
        return " ".join(q.split()).strip()

    def _fallback_classify(self, query: str) -> dict:
        """Last-resort classification when model unavailable."""
        return {
            "intent": "general_chat",
            "confidence": 0.50,
            "entities": self._extract_entities(query.lower()),
            "method": "fallback",
        }

    def get_status(self) -> dict:
        """Return router health/status for monitoring."""
        return {
            "model_loaded": self._model_loaded and self._model is not None,
            "model_path": self._model_path,
            "model_error": self._model_error,
            "fast_path_intents": list(FAST_PATH_SIGNALS.keys()),
            "gemini_threshold": GEMINI_ESCALATION_THRESHOLD,
        }


# ── Singleton ──────────────────────────────────────────────────────────────────
qwen_router = QwenRouter()
