"""
app/nlp/content_analyzer.py
Analyzes social-media & OCR screen content across selectable NLP versions:
  • v1_vader       : Ultra-fast VADER + rule/lexicon baseline + frequency keywords
  • v2_transformer : VADER + DistilBERT SST-2 + toxic-bert + keyword tagging
  • v3_deep        : Hybrid Transformer + TF-IDF n-gram keywords + topic classification

Optimized for RTX 4050 — transformer models run on GPU within 6 GB VRAM and
degrade gracefully to CPU / VADER-lite when offline or if HF weights are absent.
"""

from __future__ import annotations

import math
import re
from collections import Counter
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
    from sklearn.feature_extraction.text import TfidfVectorizer
    _SKLEARN_AVAILABLE = True
except ImportError:
    _SKLEARN_AVAILABLE = False
    TfidfVectorizer = None

try:
    from config import DEVICE, SENTIMENT_MODEL, TOXICITY_MODEL, USE_FP16
except ImportError:
    DEVICE          = "cpu"
    SENTIMENT_MODEL = "distilbert-base-uncased-finetuned-sst-2-english"
    TOXICITY_MODEL  = "unitary/toxic-bert"
    USE_FP16        = False

# ── Supported NLP Versions ────────────────────────────────────────────────────
NLP_VERSIONS = {
    "v1_vader": {
        "id": "v1_vader",
        "name": "NLP v1 — Fast VADER & Lexicon",
        "description": "Lightweight rule-based + VADER sentiment and frequency keyword extraction. Sub-5ms CPU inference.",
        "models": ["VADER Sentiment", "Regex/Lexicon Heuristics"],
    },
    "v2_transformer": {
        "id": "v2_transformer",
        "name": "NLP v2 — DistilBERT + Toxic-BERT",
        "description": "Blends VADER with DistilBERT SST-2 sentiment and unitary/toxic-bert hostility detection.",
        "models": ["VADER", SENTIMENT_MODEL, TOXICITY_MODEL],
    },
    "v3_deep": {
        "id": "v3_deep",
        "name": "NLP v3 — Hybrid TF-IDF & Topic Deep Analyzer",
        "description": "Full transformer pipeline plus TF-IDF n-gram keyword extraction and feed topic classification.",
        "models": ["VADER", SENTIMENT_MODEL, TOXICITY_MODEL, "TF-IDF Keyphrase Extractor"],
    },
}

# ── Lazy-loaded pipelines (loaded once on first call) ────────────────────────
_sentiment_pipeline = None
_toxicity_pipeline  = None
_sentiment_unavailable = False
_toxicity_unavailable  = False
_vader              = SentimentIntensityAnalyzer()


def _get_sentiment_pipeline():
    global _sentiment_pipeline, _sentiment_unavailable
    if not _HF_AVAILABLE or _sentiment_unavailable:
        return None
    if _sentiment_pipeline is None:
        try:
            print("[NLP] Loading sentiment model...")
            _sentiment_pipeline = hf_pipeline(
                "text-classification",
                model    = SENTIMENT_MODEL,
                device   = 0 if DEVICE == "cuda" else -1,
                dtype    = torch.float16 if USE_FP16 else torch.float32,
            )
        except Exception as exc:
            print(f"[NLP] Sentiment model fallback to VADER ({exc})")
            _sentiment_unavailable = True
            return None
    return _sentiment_pipeline


def _get_toxicity_pipeline():
    global _toxicity_pipeline, _toxicity_unavailable
    if not _HF_AVAILABLE or _toxicity_unavailable:
        return None
    if _toxicity_pipeline is None:
        try:
            print("[NLP] Loading toxicity model...")
            _toxicity_pipeline = hf_pipeline(
                "text-classification",
                model    = TOXICITY_MODEL,
                device   = 0 if DEVICE == "cuda" else -1,
                dtype    = torch.float16 if USE_FP16 else torch.float32,
            )
        except Exception as exc:
            print(f"[NLP] Toxicity model fallback to lexicon ({exc})")
            _toxicity_unavailable = True
            return None
    return _toxicity_pipeline


# ── Lexicons & Stopwords ──────────────────────────────────────────────────────
DOOM_KEYWORDS = [
    "collapse", "apocalypse", "crisis", "disaster", "catastrophe",
    "doom", "doomed", "chaos", "extinction", "war", "nuclear", "crash",
    "depression", "suicide", "hopeless", "irreversible", "end of",
    "they don't want you to know", "wake up", "breaking:", "just in:",
    "panic", "recession", "emergency", "deadly", "fatal", "threat",
]

RAGE_KEYWORDS = {
    "shocking", "outrageous", "exposed", "destroyed", "cancelled", "cancel",
    "disgusting", "liar", "lies", "corrupt", "scam", "fraud", "furious",
    "unacceptable", "boycott", "insane", "pathetic", "trash", "idiot",
}

TOXIC_LEXICON = {
    "hate", "stupid", "idiot", "moron", "loser", "pathetic", "kill",
    "die", "trash", "worthless", "shut up", "disgusting", "toxic", "ugly",
}

MISINFO_KEYWORDS = {
    "secret", "cure", "coverup", "hiding", "deleted", "censored", "banned",
    "truth", "proven", "mainstream", "media", "exposed", "conspiracy",
}

RAGE_BAIT_PATTERNS = [
    r"\b(SHOCKING|OUTRAGEOUS|EXPOSED|DESTROYED|CANCELLED)\b",
    r"(can't believe|how dare|absolutely disgusting)",
    r"(share before (it's|its) deleted)",
    r"(retweet if you|like if you agree)",
]

TOPIC_KEYWORDS = {
    "Crisis & Geopolitics": {"war", "nuclear", "crisis", "collapse", "economy", "recession", "crash", "emergency", "government", "protest", "attack"},
    "Outrage & Drama": {"exposed", "cancelled", "boycott", "drama", "scandal", "furious", "corrupt", "liar", "disgusting", "shocking"},
    "Health & Misinfo Claims": {"cure", "vaccine", "doctors", "scientists", "secret", "miracle", "study", "hidden", "symptom", "disease"},
    "Mental Health & Mood": {"anxiety", "stress", "depression", "burnout", "lonely", "tired", "overwhelmed", "sleep", "panic", "calm", "mindful"},
    "Tech & Productivity": {"ai", "code", "software", "app", "startup", "model", "data", "tech", "screen", "work", "focus"},
    "Calm & Lifestyle": {"morning", "walk", "grateful", "peace", "nature", "coffee", "family", "music", "book", "sun", "happy", "relaxed"},
}

STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "you", "your", "are", "was",
    "were", "have", "has", "had", "not", "but", "from", "they", "their", "them",
    "what", "when", "where", "which", "who", "will", "would", "could", "should",
    "about", "into", "just", "than", "then", "there", "these", "those", "been",
    "being", "also", "more", "most", "some", "such", "only", "very", "over",
    "all", "any", "can", "did", "does", "doing", "its", "it's", "our", "out",
    "she", "him", "his", "her", "hers", "how", "why", "now", "here", "one", "two",
    # UI / browser / social chrome noise filtered out of OCR keyword extraction
    "like", "comment", "share", "retweet", "reply", "follow", "following",
    "followers", "subscribe", "subscribed", "home", "explore", "search",
    "notifications", "messages", "profile", "settings", "menu", "more", "view",
    "views", "hours", "minutes", "ago", "sponsored", "http", "https", "www",
    "com", "org", "net", "click", "open", "close", "tab", "window", "chrome",
    "regain", "clarity", "localhost",
}


# ── Main analyzer ─────────────────────────────────────────────────────────────

class ContentAnalyzer:

    def __init__(self, nlp_version: str = "v3_deep"):
        self.nlp_version = nlp_version if nlp_version in NLP_VERSIONS else "v3_deep"

    def set_version(self, version: str) -> dict:
        if version not in NLP_VERSIONS:
            raise ValueError(f"Unsupported NLP version '{version}'. Choose from: {list(NLP_VERSIONS.keys())}")
        self.nlp_version = version
        return self.get_version_info()

    def get_version_info(self) -> dict:
        return {
            "active": self.nlp_version,
            "details": NLP_VERSIONS[self.nlp_version],
            "available": list(NLP_VERSIONS.values()),
        }

    def analyze(self, text: str, version_override: str | None = None) -> dict:
        """
        Returns a unified content analysis dict with extracted keywords & topic.
        All risk scores are 0.0–1.0 (higher = more of that signal).
        """
        text = (text or "").strip()
        if not text:
            return self._empty_result()

        mode = version_override if version_override in NLP_VERSIONS else self.nlp_version

        sentiment   = self._sentiment(text, mode)
        toxicity    = self._toxicity(text, mode)
        doom_score  = self._doom_score(text)
        rage_score  = self._rage_bait_score(text)
        misinfo     = self._misinformation_risk(text)
        keywords    = self.extract_keywords(text, mode=mode, top_k=8)
        topic       = self._classify_topic(text, keywords)

        # Overall harm score — weighted combination
        harm_score = (
            0.30 * toxicity +
            0.25 * doom_score +
            0.25 * rage_score +
            0.20 * misinfo
        )
        # Mildly incorporate strong negative sentiment when keywords/patterns aren't explicit
        if sentiment["score"] < -0.55 and harm_score < 0.45:
            harm_score = min(1.0, harm_score + 0.12)

        # Human-readable flags
        flags = []
        if toxicity    > 0.6: flags.append("🚨 Toxic")
        if rage_score  > 0.5: flags.append("😡 Rage-bait")
        if doom_score  > 0.5: flags.append("😰 Doom content")
        if misinfo     > 0.5: flags.append("⚠️  Possible misinformation")

        return {
            "sentiment_label":  sentiment["label"],
            "sentiment_score":  round(sentiment["score"], 3),   # fused or VADER compound (-1 to 1)
            "vader_score":      round(sentiment["vader"], 3),
            "transformer_score": sentiment.get("transformer"),
            "toxicity":         round(toxicity, 3),
            "doom_score":       round(doom_score, 3),
            "rage_bait_score":  round(rage_score, 3),
            "misinfo_risk":     round(misinfo, 3),
            "harm_score":       round(harm_score, 3),
            "flags":            flags,
            "is_harmful":       harm_score > 0.45,
            "keywords":         keywords,
            "top_keywords":     [k["word"] for k in keywords],
            "topic":            topic,
            "nlp_version":      mode,
        }

    # ── Keyword Extraction ────────────────────────────────────────────────────

    def extract_keywords(self, text: str, mode: str = "v3_deep", top_k: int = 8) -> list[dict]:
        """
        Extracts meaningful keywords/phrases from OCR or pasted text and tags
        each keyword with its emotional/risk category and salience weight.
        """
        tokens = re.findall(r"[a-zA-Z][a-zA-Z'-]{2,24}", text.lower())
        filtered = [t for t in tokens if t not in STOPWORDS and len(t) >= 3]
        if not filtered:
            return []

        scores: dict[str, float] = {}

        if mode == "v3_deep" and _SKLEARN_AVAILABLE and len(filtered) >= 4:
            # Split into sentences/lines for TF-IDF salience across the visible screen
            chunks = [c.strip() for c in re.split(r"[\n.!?;]+", text) if len(c.strip()) > 3]
            if len(chunks) < 2:
                chunks = [text]
            try:
                vec = TfidfVectorizer(
                    stop_words=list(STOPWORDS),
                    ngram_range=(1, 2),
                    max_features=40,
                    token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z'-]{2,20}\b",
                )
                mat = vec.fit_transform(chunks)
                names = vec.get_feature_names_out()
                weights = mat.sum(axis=0).A1
                for term, w in zip(names, weights):
                    scores[term] = float(w)
            except Exception:
                scores = {}

        if not scores:
            counts = Counter(filtered)
            total = max(len(filtered), 1)
            for word, cnt in counts.most_common(25):
                # Boost longer, less-generic words slightly
                scores[word] = (cnt / total) * (1.0 + min(len(word), 10) * 0.05)

        ranked = []
        for term, base_w in scores.items():
            tag = self._tag_keyword(term)
            # Boost risk-bearing keywords so algorithmic triggers surface clearly
            risk_boost = 1.35 if tag != "neutral" else 1.0
            final_w = round(min(base_w * risk_boost, 1.0) if base_w <= 1.0 else base_w * risk_boost, 3)
            ranked.append({
                "word": term,
                "score": round(final_w, 3),
                "category": tag,
            })

        ranked.sort(key=lambda x: (x["category"] != "neutral", x["score"]), reverse=True)
        # Deduplicate overlapping unigrams if a bigram with the same word already won
        seen = set()
        deduped = []
        for item in ranked:
            if item["word"] in seen:
                continue
            seen.add(item["word"])
            deduped.append(item)
            if len(deduped) >= top_k:
                break
        return deduped

    def _tag_keyword(self, term: str) -> str:
        low = term.lower()
        parts = set(low.split())
        if any(kw in low for kw in DOOM_KEYWORDS):
            return "doom"
        if parts & RAGE_KEYWORDS:
            return "rage"
        if parts & TOXIC_LEXICON:
            return "toxic"
        if parts & MISINFO_KEYWORDS:
            return "misinfo"
        vader_w = _vader.polarity_scores(low)["compound"]
        if vader_w <= -0.35:
            return "negative"
        if vader_w >= 0.35:
            return "positive"
        return "neutral"

    def _classify_topic(self, text: str, keywords: list[dict]) -> str:
        words = set(re.findall(r"[a-zA-Z]{3,}", text.lower()))
        words.update(k["word"] for k in keywords)
        best_topic = "General Social Feed"
        best_hits = 0
        for topic, vocab in TOPIC_KEYWORDS.items():
            hits = len(words & vocab)
            if hits > best_hits:
                best_hits = hits
                best_topic = topic
        return best_topic

    # ── Sub-analyzers ─────────────────────────────────────────────────────────

    def _sentiment(self, text: str, mode: str) -> dict:
        vader_scores = _vader.polarity_scores(text)
        vader_compound = float(vader_scores["compound"])
        transformer_val = None

        compound = vader_compound
        if mode in ("v2_transformer", "v3_deep"):
            pipe = _get_sentiment_pipeline()
            if pipe is not None:
                try:
                    res = pipe(text[:512], truncation=True)[0]
                    lbl = res["label"].upper()
                    conf = float(res["score"])
                    t_signed = conf if lbl == "POSITIVE" else -conf
                    transformer_val = round(t_signed, 3)
                    # Blend 55% DistilBERT + 45% VADER for calibrated valence
                    compound = 0.55 * t_signed + 0.45 * vader_compound
                except Exception:
                    pass

        return {
            "label": "POSITIVE" if compound >= 0.05 else
                     "NEGATIVE" if compound <= -0.05 else "NEUTRAL",
            "score": compound,
            "vader": vader_compound,
            "transformer": transformer_val,
        }

    def _toxicity(self, text: str, mode: str) -> float:
        if mode != "v1_vader":
            try:
                pipe = _get_toxicity_pipeline()
                if pipe is not None:
                    result = pipe(text[:512], truncation=True)[0]
                    if result["label"].upper() in ("TOXIC", "LABEL_1"):
                        return float(result["score"])
                    return float(1.0 - result["score"])
            except Exception:
                pass
        # Fast lexicon fallback (used in v1_vader or when toxic-bert unavailable)
        words = re.findall(r"[a-zA-Z]{2,}", text.lower())
        hits = sum(1 for w in words if w in TOXIC_LEXICON)
        return min(hits / 3.0, 1.0)

    def _doom_score(self, text: str) -> float:
        text_lower = text.lower()
        hits = sum(1 for kw in DOOM_KEYWORDS if kw in text_lower)
        return min(hits / 4.0, 1.0)   # caps at 1.0 after 4 hits

    def _rage_bait_score(self, text: str) -> float:
        hits = sum(
            1 for p in RAGE_BAIT_PATTERNS
            if re.search(p, text, re.IGNORECASE)
        )
        words      = text.split()
        caps_ratio = sum(1 for w in words if w.isupper() and len(w) > 2) / max(len(words), 1)
        return min((hits / 3.0) * 0.7 + caps_ratio * 0.3, 1.0)

    def _misinformation_risk(self, text: str) -> float:
        """
        Lightweight heuristic — flags clickbait phrasing typical of misinfo.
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
            "vader_score": 0.0, "transformer_score": None,
            "toxicity": 0.0, "doom_score": 0.0,
            "rage_bait_score": 0.0, "misinfo_risk": 0.0,
            "harm_score": 0.0, "flags": [], "is_harmful": False,
            "keywords": [], "top_keywords": [],
            "topic": "General Social Feed",
            "nlp_version": self.nlp_version,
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
