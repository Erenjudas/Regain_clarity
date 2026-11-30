# 🧠 Clarity — Mental Health + Content Intelligence for Gen Z

> Doomscrolling and mental health aren't separate problems. Toxic content consumption IS the mental health crisis. Clarity detects both and intervenes in real-time.

---

## Architecture

```
[Webcam] ──► CV Emotion Detector (DeepFace / RTX 4050)
                        │
[Content] ──► NLP Content Analyzer (DistilBERT + toxic-bert)
                        │
              Mood Tracker (time-series fusion)
                        │
              RAG Intervention Engine (ChromaDB + sentence-transformers)
                        │
              FastAPI Backend ──► Streamlit Dashboard
```

---

## Hardware Requirements (your setup is perfect)
- GPU: RTX 4050 6GB VRAM — runs all models simultaneously
- RAM: 16GB — ChromaDB + models fit comfortably
- CUDA 11.8+ recommended

---

## Setup

```bash
# 1. Create conda environment
conda create -n clarity python=3.10
conda activate clarity

# 2. Install PyTorch with CUDA first
pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu118

# 3. Install all other deps
pip install transformers sentence-transformers chromadb langchain \
    deepface fer opencv-python mediapipe vaderSentiment \
    fastapi uvicorn pydantic streamlit plotly requests \
    faiss-cpu numpy pandas pillow python-dotenv

# 4. Copy env file
cp .env.example .env
# (optionally add API keys)

# 5. Download spacy model
python -m spacy download en_core_web_sm
```

---

## Run

### Terminal 1 — Start the API
```bash
conda activate clarity
uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### Terminal 2 — Start the UI
```bash
conda activate clarity
streamlit run frontend/streamlit_app.py
```

Then open: **http://localhost:8501**

---

## Project Structure

```
clarity/
├── config.py                     # Hardware-aware config (auto-detects RTX 4050)
├── main.py                       # FastAPI entry point
├── app/
│   ├── cv/
│   │   └── emotion_detector.py   # Real-time facial emotion (DeepFace)
│   ├── nlp/
│   │   └── content_analyzer.py   # Toxicity + sentiment + doom detection
│   ├── rag/
│   │   ├── knowledge_base.py     # ChromaDB vector store
│   │   └── intervention_engine.py # CBT technique retrieval
│   ├── mood/
│   │   └── tracker.py            # Rolling mood time-series
│   ├── api/
│   │   └── routes.py             # All FastAPI endpoints
│   └── data/
│       └── cbt_techniques.txt    # CBT knowledge base
├── frontend/
│   └── streamlit_app.py          # Full demo UI
├── db/                           # ChromaDB persistent storage
└── models/                       # Model weight cache
```

---

## Demo Script (for judges)

1. Open the Streamlit UI
2. Select **"😰 Doom content"** from the dropdown → Analyze
3. Watch harm score, flags, and intervention card appear
4. Switch to **"😡 Rage-bait"** → notice different intervention triggered
5. Point webcam at yourself — mood dashboard updates live
6. Show the **mood chart** declining as harmful content is analyzed
7. Hit **"Reset Baseline"** → show mood recovering

---

## API Endpoints

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | Health check |
| `/api/analyze/content` | POST | Analyze a text post |
| `/api/mood/state` | GET | Current mood state |
| `/api/intervene` | POST | Full pipeline — content + mood → intervention |
| `/api/mood/weekly` | GET | Weekly insights |
| `/api/camera/emotion` | GET | Latest camera emotion |
