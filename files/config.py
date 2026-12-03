import os
from pathlib import Path
from dotenv import load_dotenv

# ── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR   = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")
load_dotenv() # Fallback to current directory or system env
DATA_DIR   = BASE_DIR / "app" / "data"
DB_DIR     = BASE_DIR / "db"
MODELS_DIR = BASE_DIR / "models"

# ── Hardware (RTX 4050 — 6 GB VRAM) ─────────────────────────────────────────
try:
    import torch
    DEVICE     = "cuda" if torch.cuda.is_available() else "cpu"
    USE_FP16   = DEVICE == "cuda"          # half-precision on GPU → saves ~50% VRAM
    print(f"[Clarity] Running on: {DEVICE.upper()}")
    if DEVICE == "cuda":
        print(f"[Clarity] GPU: {torch.cuda.get_device_name(0)}")
        print(f"[Clarity] VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")
except ImportError:
    DEVICE   = "cpu"
    USE_FP16 = False
    print("[Clarity] torch not installed — running in CPU/NLP-lite mode")

BATCH_SIZE = 8                          # safe for 6 GB VRAM

# ── Models ────────────────────────────────────────────────────────────────────
# Chosen to fit within 6 GB VRAM alongside other pipeline components
EMBEDDING_MODEL   = "sentence-transformers/all-MiniLM-L6-v2"   # 80 MB — fast embeddings
SENTIMENT_MODEL   = "distilbert-base-uncased-finetuned-sst-2-english"  # 250 MB
TOXICITY_MODEL    = "unitary/toxic-bert"                         # 420 MB
EMOTION_CV_BACKEND = "opencv"          # fastest backend; retinaface is accurate but slow

# ── RAG ───────────────────────────────────────────────────────────────────────
CHROMA_COLLECTION_CBT      = "cbt_techniques"
CHROMA_COLLECTION_FACTS    = "fact_sources"
RAG_TOP_K                  = 3

# ── Mood Tracking ─────────────────────────────────────────────────────────────
MOOD_WINDOW_SECONDS        = 300       # 5-min rolling window
SPIRAL_THRESHOLD           = -0.35    # compound sentiment below this → alert
ANXIETY_SPIKE_THRESHOLD    = 0.40     # 40% mood drop → intervention triggered

# ── API ───────────────────────────────────────────────────────────────────────
API_HOST = "0.0.0.0"
API_PORT = 8000

# ── LLM — Gemini ─────────────────────────────────────────────────────────────
GEMINI_API_KEY        = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL          = "gemini-2.5-flash"     # kept for backward compat
GEMINI_PRIMARY_MODEL  = os.getenv("GEMINI_PRIMARY_MODEL",  "gemini-2.5-flash")
GEMINI_FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")
USE_LOCAL_LLM         = not bool(GEMINI_API_KEY)
