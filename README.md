# Regain Clarity

Regain Clarity is a desktop and browser companion designed to combat doomscrolling, compulsive feed checking, and digital fatigue. Social platforms maximize session length by promoting high-arousal content, leaving users feeling drained, anxious, or agitated. Regain Clarity runs unobtrusively alongside daily browsing, detecting toxic, doom-inducing, and manipulative material in real time, tracking stress signals, and surfacing brief, timely grounding exercises before doom loops take hold.

---

## Why Regain Clarity?

Algorithms favor content that triggers emotional reaction over calm consumption. Over time, constant exposure to alarming news, rage-bait, and polarized feeds disrupts concentration and creates persistent digital anxiety. 

Regain Clarity tackles this at two layers:
1. **Content Intelligence**: It inspects the tone, severity, and cognitive distortion in text you are reading or testing, identifying whether it relies on panic triggers, hostility, or misleading claims.
2. **Physiological & Affective Feedback**: Through optional webcam monitoring and session tracking, it correlates content consumption with facial affect (micro-expressions of stress or fatigue) to flag when a user is spiraling.

When stress accumulates, instead of intrusive popups or hard locks, it provides quiet, evidence-based cognitive behavioral resets (e.g., 4-4-4 box breathing, thought reframing, or physical break reminders).

---

## System Architecture

```
[Screen / Feed Text] ───► [NLP Analyzer: DistilBERT + toxic-bert + VADER]
                                        │
[Webcam Stream (Opt)] ──► [CV Emotion Engine: DeepFace / OpenCV]
                                        │
                               [Mood State Tracker]
                             (Rolling Sentiment Decay)
                                        │
                         [CBT Intervention Retrieval]
                             (ChromaDB Vector Store)
                                        │
                         [FastAPI Orchestration Core]
                                ┌───────┴───────┐
                                ▼               ▼
                      [Vanilla JS Web UI]  [Chrome Extension]
```

---

## Technical Stack & Deep Dive

### Natural Language Processing (NLP)
- **Toxicity & Hostility Detection**: Uses `unitary/toxic-bert` to flag hostile, toxic, or abusive phrasing.
- **Sentiment & Doomscrolling Classification**: DistilBERT (`distilbert-base-uncased-finetuned-sst-2-english`) combined with VADER sentiment scoring analyzes sentence valence, compound sentiment, and doom-heavy panic patterns.
- **Rage-Bait & Misinformation Risk Scoring**: Custom heuristics evaluate sensationalism, panic phrasing, and manipulative engagement hooks.

### Computer Vision (CV)
- **Facial Emotion Recognition**: Uses `deepface` with an OpenCV Haar/DNN backend to capture expression changes (calm, neutral, sad, angry, stressed) at periodic sampling intervals without recording or storing raw video feeds.

### Vector Knowledge Base & Retrieval (RAG)
- **CBT Knowledge Store**: ChromaDB vector database indexed with `sentence-transformers/all-MiniLM-L6-v2`. It stores cognitive behavioral therapy (CBT) protocols, grounding exercises, and de-escalation practices.
- **Intervention Engine**: Queries the vector store dynamically based on current mood drop severity and content trigger category.

### Application & Delivery Layers
- **Backend**: FastAPI with async background tasks, CORS support, and Pydantic request validation.
- **Frontend**: Lightweight vanilla HTML5/CSS/JavaScript dashboard running on port 3000, styled with clean editorial typography and responsive state cards.
- **Browser Extension**: Manifest V3 extension located in `files/extension/` for in-browser inspection.
- **Desktop Alerts**: Windows notification bridge (`desktop_notifier.py`) delivering subtle toast notifications when a spiral is detected.

---

## Visual UI & UX Walkthrough

### 1. Overview Dashboard
Central monitoring dashboard summarizing session duration, analyzed items, detected stress triggers, current wellbeing score, and the mood history trendline.

![Overview Dashboard](docs/screenshots/overview.png)

---

### 2. Content Check
Interactive testing tool to inspect any social post, news snippet, or comment thread. Shows sentiment score, doom probability, rage-bait flags, plain-language explanation, and recommended recovery step.

![Content Check](docs/screenshots/content-check.png)

---

### 3. Live Screen Monitoring
Configurable background scanner with start, pause, resume, and single-scan controls. Includes scan interval controls and notification history.

![Live Monitoring](docs/screenshots/live-monitoring.png)

---

### 4. Mood Insights & Weekly Reflection
Tracks baseline drift across time, dominant facial expressions, and pattern frequency to highlight when digital consumption consistently correlates with emotional drops.

![Mood Insights](docs/screenshots/mood-insights.png)

---

### 5. Therapy Mode
Dedicated de-escalation interface featuring an interactive 4-4-4 calm breathing timer, grounding guides, and CBT exercises (thought reframing, digital pause, anger reset).

![Therapy Mode](docs/screenshots/therapy-mode.png)

---

## Getting Started

### Prerequisites
- Python 3.10+
- Modern Web Browser (Chrome, Edge, Firefox)
- Optional: NVIDIA GPU (CUDA 11.8+) for accelerated DeepFace inference

### Installation

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Erenjudas/Regain_clarity.git
   cd Regain_clarity
   ```

2. **Set up Python Virtual Environment:**
   ```bash
   cd files
   python -m venv .venv
   .venv\Scripts\activate   # Windows (or source .venv/bin/activate on Linux/macOS)
   pip install -r requirements.txt  # or install dependencies: fastapi uvicorn transformers torch sentence-transformers chromadb deepface opencv-python
   ```

3. **Configure Environment:**
   ```bash
   cp .env.example .env
   ```
   Add your optional Google Gemini API key in `files/.env` if you want AI-generated weekly reflection summaries:
   ```env
   GEMINI_API_KEY=your_api_key_here
   ```

### Running the Project

**Windows Launcher:**
Run the included batch script from the `files` directory:
```cmd
files\start.bat
```

**Manual Start:**
Open two terminal windows:

Terminal 1 (Backend):
```bash
cd files
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Terminal 2 (Frontend UI):
```bash
cd files/frontend
python -m http.server 3000
```

Access the interface:
- Frontend Dashboard: `http://localhost:3000`
- FastAPI Documentation / Swagger: `http://localhost:8000/docs`
