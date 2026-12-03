"""
app/rag/intervention_engine.py
Combines mood state + content analysis → retrieves the best CBT intervention.
"""

from app.rag.knowledge_base import cbt_kb
from app.rag.gemini_client import generate_intervention_message, generate_content_explanation
from config import SPIRAL_THRESHOLD, ANXIETY_SPIKE_THRESHOLD


class InterventionEngine:

    def should_intervene(self, mood_state: dict, content_result: dict) -> bool:
        """
        Returns True if an intervention should be triggered.
        mood_state comes from MoodTracker.get_state()
        content_result comes from ContentAnalyzer.analyze()
        """
        compound     = mood_state.get("compound_score", 0.0)
        mood_drop    = mood_state.get("mood_drop_pct", 0.0)
        harm_score   = content_result.get("harm_score", 0.0)
        is_spiraling = mood_state.get("is_spiraling", False)

        return (
            is_spiraling or
            compound     < SPIRAL_THRESHOLD or
            mood_drop    > ANXIETY_SPIKE_THRESHOLD or
            harm_score   > 0.65
        )

    def get_intervention(self, mood_state: dict, content_result: dict) -> dict:
        """
        Builds a RAG query from current state and retrieves the best technique.
        Returns a structured intervention card.
        """
        query   = self._build_query(mood_state, content_result)
        results = cbt_kb.query(query, n_results=2)

        if not results:
            return self._fallback_intervention()

        technique_text = results[0]
        technique      = self._parse_technique(technique_text)

        emotion    = mood_state.get("dominant_emotion", "stressed")
        mood_drop  = mood_state.get("mood_drop_pct", 0.0)
        flags      = content_result.get("flags", [])

        # Build the base card
        card = {
            "technique_name": technique.get("name", "Breathing Exercise"),
            "duration":       technique.get("duration", "5 minutes"),
            "steps":          technique.get("steps", []),
            "why":            technique.get("why", ""),
            "raw_text":       technique_text,
            "query_used":     query,
            "severity":       self._severity(mood_state, content_result),
        }

        # ── Gemini enrichment (with local fallback if unavailable) ────────────
        try:
            card["headline"] = generate_intervention_message(mood_state, content_result, card)
        except Exception:
            card["headline"] = self._build_headline(emotion, mood_drop, flags)

        try:
            card["content_explanation"] = generate_content_explanation(content_result)
        except Exception:
            card["content_explanation"] = f"Flagged for: {', '.join(flags)}." if flags else ""

        return card

    # ── Internal ──────────────────────────────────────────────────────────────

    def _build_query(self, mood_state: dict, content_result: dict) -> str:
        emotion   = mood_state.get("dominant_emotion", "anxious")
        flags     = content_result.get("flags", [])
        sentiment = content_result.get("sentiment_label", "NEGATIVE")

        parts = [emotion]
        if "😰 Doom content" in flags:    parts.append("doom scrolling")
        if "😡 Rage-bait" in flags:       parts.append("angry frustrated")
        if "⚠️  Possible misinformation" in flags: parts.append("anxious uncertain")
        if sentiment == "NEGATIVE":        parts.append("negative thoughts")

        return " ".join(parts)

    def _parse_technique(self, text: str) -> dict:
        """Extracts structured fields from a CBT technique text block."""
        lines  = text.strip().split("\n")
        result = {"steps": []}

        for line in lines:
            line = line.strip()
            if line.startswith("TECHNIQUE:"):
                result["name"] = line.replace("TECHNIQUE:", "").strip()
            elif line.startswith("DURATION:"):
                result["duration"] = line.replace("DURATION:", "").strip()
            elif line.startswith("WHY:"):
                result["why"] = line.replace("WHY:", "").strip()
            elif line and line[0].isdigit() and ". " in line:
                result["steps"].append(line)

        return result

    def _build_headline(self, emotion: str, mood_drop: float, flags: list) -> str:
        if mood_drop > 0.5:
            return f"Your mood dropped {int(mood_drop*100)}% in the last 5 minutes — let's reset."
        if "😰 Doom content" in flags:
            return "You've been exposed to a lot of heavy content. Time for a break."
        if "😡 Rage-bait" in flags:
            return "That content was designed to make you angry. Don't let it win."
        if emotion in ("sad", "fear"):
            return "We noticed you seem down. Here's something that might help."
        return "You've been scrolling for a while. A quick reset could help."

    def _severity(self, mood_state: dict, content_result: dict) -> str:
        score = content_result.get("harm_score", 0)
        drop  = mood_state.get("mood_drop_pct", 0)
        if score > 0.8 or drop > 0.6: return "HIGH"
        if score > 0.5 or drop > 0.3: return "MEDIUM"
        return "LOW"

    def _fallback_intervention(self) -> dict:
        return {
            "headline":       "Take a breath — you've been online for a while.",
            "technique_name": "Box Breathing",
            "duration":       "4 minutes",
            "steps": [
                "1. Inhale for 4 seconds",
                "2. Hold for 4 seconds",
                "3. Exhale for 4 seconds",
                "4. Hold for 4 seconds",
                "5. Repeat 4–6 times",
            ],
            "why":      "Activates your parasympathetic nervous system within minutes.",
            "severity": "LOW",
        }


# ── Singleton ─────────────────────────────────────────────────────────────────
intervention_engine = InterventionEngine()
