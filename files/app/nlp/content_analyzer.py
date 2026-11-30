"""
app/nlp/content_analyzer.py
Analyzes social-media content for:
  • Sentiment (DistilBERT SST-2)
  • Toxicity / rage-bait (toxic-bert)
  • Doom / anxiety keywords (rule-based, fast)
  • Misinformation risk score

Optimized for RTX 4050 — both models run on GPU simultaneously within 6 GB VRAM.
"""

import re
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

# ── Optional heavy ML dependencies — degrade gracefully if missing ─────────────
try:
    import torch
    from transformers import pipeline as hf_pipeline
    _HF_AVAILABLE = True
except ImportError:
    _HF_AVAILABLE = False
    torch = None
    hf_pipeline = None

try:
    from config import DEVICE, SENTIMENT_MODEL, TOXICITY_MODEL, USE_FP16
except ImportError:
    DEVICE          = "cpu"
    SENTIMENT_MODEL = "distilbert-base-uncased-finetuned-sst-2-english"
    TOXICITY_MODEL  = "unitary/toxic-bert"
    USE_FP16        = False

# ── Lazy-loaded pipelines (loaded once on first call) ────────────────────────
_sentiment_pipeline = None
_toxicity_pipeline  = None
_vader              = SentimentIntensityAnalyzer()

def _get_sentiment_pipeline():
    global _sentiment_pipeline
    if not _HF_AVAILABLE:
        return None
    if _sentiment_pipeline is None:
        print("[NLP] Loading sentiment model...")
        _sentiment_pipeline = hf_pipeline(
            "text-classification",
            model    = SENTIMENT_MODEL,
            device   = 0 if DEVICE == "cuda" else -1,
            dtype    = torch.float16 if USE_FP16 else torch.float32,
        )
    return _sentiment_pipeline

def _get_toxicity_pipeline():
    global _toxicity_pipeline
    if not _HF_AVAILABLE:
        return None
    if _toxicity_pipeline is None:
        print("[NLP] Loading toxicity model...")
        _toxicity_pipeline = hf_pipeline(
            "text-classification",
            model    = TOXICITY_MODEL,
            device   = 0 if DEVICE == "cuda" else -1,
            dtype    = torch.float16 if USE_FP16 else torch.float32,
        )
    return _toxicity_pipeline

# ── Doom / anxiety keyword lexicon ───────────────────────────────────────────
DOOM_KEYWORDS = [
    "collapse", "apocalypse", "crisis", "disaster", "catastrophe",
    "doom", "chaos", "extinction", "war", "nuclear", "crash",
    "depression", "suicide", "hopeless", "irreversible", "end of",
    "they don't want you to know", "wake up", "breaking:", "JUST IN:",
]

RAGE_BAIT_PATTERNS = [
    r"\b(SHOCKING|OUTRAGEOUS|EXPOSED|DESTROYED|CANCELLED)\b",
    r"(can't believe|how dare|absolutely disgusting)",
    r"(share before (it's|its) deleted)",
    r"(retweet if you|like if you agree)",
]

# ── Main analyzer ─────────────────────────────────────────────────────────────

class ContentAnalyzer:

    def analyze(self, text: str) -> dict:
        """
        Returns a unified content analysis dict.
        All scores are 0.0–1.0 (higher = more of that signal).
        """
        text = text.strip()
        if not text:
            return self._empty_result()

        sentiment   = self._sentiment(text)
        toxicity    = self._toxicity(text)
        doom_score  = self._doom_score(text)
        rage_score  = self._rage_bait_score(text)
        misinfo     = self._misinformation_risk(text)

        # Overall harm score — weighted combination
        harm_score = (
            0.30 * toxicity +
            0.25 * doom_score +
            0.25 * rage_score +
            0.20 * misinfo
        )

        # Human-readable flag
        flags = []
        if toxicity    > 0.6: flags.append("🚨 Toxic")
        if rage_score  > 0.5: flags.append("😡 Rage-bait")
        if doom_score  > 0.5: flags.append("😰 Doom content")
        if misinfo     > 0.5: flags.append("⚠️  Possible misinformation")

        return {
            "sentiment_label":  sentiment["label"],
            "sentiment_score":  sentiment["score"],          # VADER compound (-1 to 1)
            "toxicity":         round(toxicity, 3),
            "doom_score":       round(doom_score, 3),
            "rage_bait_score":  round(rage_score, 3),
            "misinfo_risk":     round(misinfo, 3),
            "harm_score":       round(harm_score, 3),
            "flags":            flags,
            "is_harmful":       harm_score > 0.45,
        }

    # ── Sub-analyzers ─────────────────────────────────────────────────────────

    def _sentiment(self, text: str) -> dict:
        scores = _vader.polarity_scores(text)
        compound = scores["compound"]
        return {
            "label": "POSITIVE" if compound >= 0.05 else
                     "NEGATIVE" if compound <= -0.05 else "NEUTRAL",
            "score": compound,
        }

    def _toxicity(self, text: str) -> float:
        try:
            pipe = _get_toxicity_pipeline()
            if pipe is None:
                return 0.0
            result = pipe(text[:512], truncation=True)[0]
            if result["label"].upper() in ("TOXIC", "LABEL_1"):
                return result["score"]
            return 1.0 - result["score"]
        except Exception:
            return 0.0

    def _doom_score(self, text: str) -> float:
        text_lower = text.lower()
        hits = sum(1 for kw in DOOM_KEYWORDS if kw in text_lower)
        return min(hits / 4.0, 1.0)   # caps at 1.0 after 4 hits

    def _rage_bait_score(self, text: str) -> float:
        hits = sum(
            1 for p in RAGE_BAIT_PATTERNS
            if re.search(p, text, re.IGNORECASE)
        )
        # All-caps check — common rage-bait signal
        words      = text.split()
        caps_ratio = sum(1 for w in words if w.isupper() and len(w) > 2) / max(len(words), 1)
        return min((hits / 3.0) * 0.7 + caps_ratio * 0.3, 1.0)

    def _misinformation_risk(self, text: str) -> float:
        """
        Lightweight heuristic — flags clickbait phrasing typical of misinfo.
        A full solution would query a fact-check API (see rag/fact_checker.py).
        """
        misinfo_signals = [
            r"(doctors|scientists|government|media) (don't|won't) tell you",
            r"(proven|confirmed|official)[\s:]*(cure|secret|cover.?up)",
            r"share (this|before it.?s deleted|immediately)",
            r"mainstream media (is|are) hiding",
            r"\d+% of (people|doctors|scientists) (agree|don't know)",
        ]
        hits = sum(1 for p in misinfo_signals if re.search(p, text, re.IGNORECASE))
        return min(hits / 2.0, 1.0)

    def _empty_result(self) -> dict:
        return {
            "sentiment_label": "NEUTRAL", "sentiment_score": 0.0,
            "toxicity": 0.0, "doom_score": 0.0,
            "rage_bait_score": 0.0, "misinfo_risk": 0.0,
            "harm_score": 0.0, "flags": [], "is_harmful": False,
        }


# ── Singleton ─────────────────────────────────────────────────────────────────
content_analyzer = ContentAnalyzer()


# ── Standalone test ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    samples = [
        "Had a great day! Everything is going well.",
        "BREAKING: Government hiding the TRUTH about vaccines! Share before deleted!",
        "Climate collapse is inevitable. We're all doomed. Nothing matters anymore.",
        "Scientists don't want you to know about this cure!",
    ]
    for s in samples:
        r = content_analyzer.analyze(s)
        print(f"\n📝 {s[:60]}...")
        print(f"   Harm: {r['harm_score']} | Flags: {r['flags']}")
