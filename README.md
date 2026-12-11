# Regain Clarity

Regain Clarity is a local-first desktop and browser companion built to reduce doomscrolling, algorithmic stress, and unchecked daily screen time.

Social media platforms keep people scrolling by promoting high-arousal content such as crisis news, outrage-bait, hostile threads, and unverified claims. Over time, repeated exposure drains focus and lowers emotional wellbeing. Regain Clarity runs unobtrusively alongside your daily browsing, reads visible screen text only when you turn monitoring on, extracts keywords, evaluates what your feed algorithm is pushing, tracks optional facial mood cues, enforces personal screen-time break limits, and surfaces practical Cognitive Behavioral Therapy (CBT) resets.

> For the complete module-by-module function reference, see [PROJECT_GUIDE.md](PROJECT_GUIDE.md).

---

## Problem Statement

1. **Algorithmic Bias Toward Stress**: Recommendation feeds optimize for watch time and emotional reaction, steadily steering users toward fear, anger, and polarized topics without their awareness.
2. **Accumulated Digital Fatigue**: A single negative post feels minor, but dozens of consecutive crisis headlines or toxic comment sections create measurable mood drops and mental exhaustion.
3. **Unchecked Screen Time**: Without an active personal boundary, a short break on social media easily turns into hours of passive scrolling.
4. **Privacy Concerns**: Sending raw screen captures to external cloud servers compromises personal privacy. Processing OCR, NLP, CV, and CBT retrieval locally keeps user data on the device.

---

## Key Capabilities & How Each Layer Works

### 1. Consent-First Local Screen OCR (`ScreenMonitor`)
- Scanning runs **only** when you click **Start Monitoring** or **Scan Screen Once**. Pausing or stopping halts capture and alerts immediately.
- Automatically selects the best available local OCR engine in priority order:
  1. `tesseract` (`pytesseract` + Tesseract-OCR)
  2. `rapidocr` (`rapidocr_onnxruntime`)
  3. `windows-ocr` (Built-in Windows 10/11 `Windows.Media.Ocr` WinRT engine — works out of the box with no extra binary setup)
- Deduplicates unchanged screen frames using SHA-256 text hashing so identical screens are not re-analyzed.

### 2. Keyword Extraction & Algorithm Evaluation
- Strips browser and social-app navigation noise (`home`, `search`, `like`, `comment`, `share`, `notifications`, URLs) and extracts top recurring **keywords** and **keyphrases**.
- Tags each keyword by risk category (`doom`, `rage`, `toxic`, `misinfo`, `negative`, `positive`, `neutral`) and classifies the feed topic (for example: *Crisis & Geopolitics*, *Outrage & Drama*, *Health & Misinfo Claims*, *Mental Health & Mood*, *Tech & Productivity*, *Calm & Lifestyle*).
- Aggregates scan history into an **Algorithm Health Score (0–100)**, an **Algorithm Profile**, a plain-English **Consumption Summary**, and a clear **Stop Consuming** verdict (such as *"You have to stop consuming this feed now"* when harmful loops build up).

### 3. Multi-Version NLP Pipeline (`ContentAnalyzer`)
Users can switch NLP versions at runtime from the **Live Monitoring** tab or via `POST /api/engines/nlp`:

| Version | Name | How It Works | Best For |
|---|---|---|---|
| `v1_vader` | **NLP v1 — Fast VADER & Lexicon** | Uses VADER compound sentiment, domain lexicons (doom, rage-bait, toxicity, misinformation patterns), and word-frequency keyword extraction. | Sub-5ms CPU analysis, low-resource devices, offline speed. |
| `v2_transformer` | **NLP v2 — DistilBERT + Toxic-BERT** | Blends VADER (`45%`) with `distilbert-base-uncased-finetuned-sst-2-english` (`55%`) sentiment and `unitary/toxic-bert` hostility classification. | Higher accuracy on sarcasm, hostility, and nuanced tone. |
| `v3_deep` *(Default)* | **NLP v3 — Hybrid TF-IDF & Topic Analyzer** | Runs the full transformer sentiment/toxicity pipeline together with `scikit-learn` TF-IDF n-gram keyword extraction and feed topic classification. | Screen OCR evaluation, keyword tracking, and algorithm audits. |

*Offline Resilience*: If Hugging Face transformer weights are unavailable offline, the analyzer gracefully falls back to VADER and lexicon scoring without crashing.

### 4. Multi-Version Computer Vision (`EmotionDetector`)
Optional webcam sampling runs locally in memory without saving video frames. Four DeepFace detector backends are switchable at runtime:

| Version | Backend | Speed | Notes |
|---|---|---|---|
| `opencv` *(Default)* | OpenCV Haar/DNN | Very Fast | Best for continuous 1.5s background sampling. |
| `ssd` | OpenCV SSD | Fast | Better stability under uneven room lighting. |
| `mtcnn` | MTCNN | Moderate | Cascaded landmark detection for angled head poses. |
| `retinaface` | RetinaFace | Heavy (GPU) | Highest face localization precision when CUDA is available. |

- **Eyeglass-Friendly & Fast Smile Calibration**: Flushes stale OpenCV frame buffers before capture, applies CLAHE lighting normalization to reduce eyeglass glare/frame shadows, checks `haarcascade_smile.xml` strictly on the lower mouth region (unaffected by glasses), and applies fast EMA smoothing to mood scores.
- **No-Webcam Fallback**: Automatically switches to demo mode (`camera_available: false`) if no camera is attached.

### 5. Rolling Mood Fusion & RAG CBT Interventions
- **MoodTracker**: Combines NLP content sentiment and CV facial mood scores over a 5-minute (`300s`) rolling window against a calibrated personal baseline to detect emotional spirals.
- **ChromaDB RAG Knowledge Base**: Stores 15 structured CBT and digital-wellness protocols in `files/app/data/cbt_techniques.txt` (including *Box Breathing*, *5-4-3-2-1 Grounding*, *Digital Pause*, *Thought Reframe*, *Anger Reset*, *Misinformation Check*, *Mood Recovery Break*, *Urge Surfing*, *Algorithm Awareness Audit*, *Social Comparison & FOMO Defusion*, *20-20-20 Eye & Posture Reset*, *Catastrophic News Containment*, *Reply Delay & Toxicity Shield*, *Late-Night Wind-Down Protocol*, and *Daily Screen-Time Closure Ritual*), indexed with `sentence-transformers/all-MiniLM-L6-v2` and auto-reindexed via SHA-256 hash checks whenever the file is updated.
- **Token-Cached Gemini Coach (Optional)**: Uses `google-genai` (`gemini-2.5-flash` primary with `gemini-2.5-flash-lite` fallback) with compressed prompts, an L1 in-memory LRU cache, an L2 SQLite persistent cache (`gemini_cache.sqlite3`), 10-second HTTP timeouts, bounded HTTP 429 backoff, and deterministic local fallbacks whenever offline or rate-limited.

### 6. Daily Screen-Time & Social Media Break Reminder (`BreakTimer`)
- Set your name (for example, `Ashar`), daily limit in minutes, and target platform/goal (such as `Social Media`).
- Tracks elapsed time on a live progress bar. When the limit is reached, Regain Clarity pops up a modal reminder (*"Ashar, you have done your daily screen time — now it's time to break!"*) alongside a native Windows desktop toast notification (`winotify`), offering one-click options to open **Therapy Mode**, **Snooze 5 min**, or **Dismiss**.

---

## System Architecture

```
[Visible Screen / Paste / Extension] --> [OCR (windows-ocr / tesseract / rapidocr)]
                                                   |
                                                   v
                                    [NLP Analyzer: v1 / v2 / v3]
                                    (Sentiment, Harm, Keywords, Topic)
                                                   |
[Webcam (Optional)] --> [CV Engine]                +--> [Algorithm Evaluator & Stop Verdict]
                     (DeepFace + Smile)            |
                              |                    |
                              +--------> [MoodTracker (300s Window)]
                                                   |
                                                   v
                                    [ChromaDB RAG CBT Retrieval]
                                      + [Cached Gemini Coach]
                                                   |
                                                   v
[BreakTimer + Winotify] ----------> [FastAPI Orchestration Core :8000]
                                           |               |
                                           v               v
                              [Web Dashboard :3000]  [Chrome Extension]
```

---

## Visual Themes Collection

The dashboard includes four persistent themes switchable from the top navigation bar without reloading the page. Canvas charts adapt automatically to each theme's palette.

### 1. Warm Cream (Default)
Clean editorial paper palette (`#F5F3EA` background, `#FAF6ED` panels, `#0B1325` ink, `#A9CDBE` calm celadon, `#F2B53A` amber CTA).

![Overview Warm Cream Theme](docs/screenshots/overview-cream.png)

### 2. Midnight
Low-glare dark slate palette (`#0B1120` background, `#131C31` panels, `#F1F5F9` text, `#5EEAD4` mint accent, `#F59E0B` amber CTA).

![Overview Midnight Theme](docs/screenshots/overview-midnight.png)

### 3. Calm Sage
Soft botanical green palette (`#ECF2ED` background, `#F6FAF6` panels, `#132A21` forest ink, `#6FB59A` sage accent).

![Overview Calm Sage Theme](docs/screenshots/overview-sage.png)

### 4. Soft Dusk
Twilight lavender-slate palette (`#181424` background, `#231D34` panels, `#F3EFFA` text, `#9ED2C6` calm accent).

![Overview Soft Dusk Theme](docs/screenshots/overview-dusk.png)

---

## Feature-by-Feature Walkthrough

### 5. Daily Screen-Time & Social Media Break Popup
Users set a personal daily limit (for example: *"I will stop using Social Media after X minutes"*). When the countdown finishes, both a Windows toast notification and the break modal appear immediately.

![Daily Screen Time Break Popup](docs/screenshots/break-timer-popup.png)

### 6. Content Check — Outrage-Bait & Keyword Extraction
Analyzing a sensational post surfaces plain-language explanations, detected topic (`Outrage & Drama`), active NLP version (`v3_deep`), extracted trigger keywords, and breakdown cards explaining why each signal matters.

![Content Check Outrage Analysis](docs/screenshots/content-check-rage.png)

### 7. Content Check — Doom Content, CBT Step & Technical Scores
Inspecting a fear-heavy headline retrieves a matching CBT protocol (*Thought Reframe*) and exposes exact model scores (Toxicity, Doom content, Rage-bait, Misinformation risk, Sentiment, and Harm index).

![Content Check Doom Analysis and Technical Scores](docs/screenshots/content-check-doom.png)

### 8. Algorithm Evaluation & Stop-Consuming Verdict
Aggregates keywords and sentiment across analyzed posts or OCR scans into an Algorithm Health score, identifies high-arousal loops, and warns the user when it is time to pause or stop consuming.

![Algorithm Evaluation and Consumption Summary](docs/screenshots/algorithm-evaluation.png)

### 9. Live Monitoring, Desktop Alerts & AI Engine Version Controls
Displays the active OCR engine (`windows-ocr`), start/pause/stop controls, desktop notification log, and live selectors to switch NLP versions (`v1_vader`, `v2_transformer`, `v3_deep`) and CV backends (`opencv`, `ssd`, `mtcnn`, `retinaface`).

![Live Monitoring and AI Engine Versions](docs/screenshots/live-monitoring-engines.png)

### 10. Mood Insights & Weekly Reflection
Tracks rolling emotional balance, live camera expression, baseline drift, pattern frequency bars, and a synthesized weekly summary.

![Mood Insights and Weekly Reflection](docs/screenshots/mood-insights.png)

### 11. Therapy Mode — 4-4-4 Breathing & RAG CBT Protocols
Provides an interactive 4-4-4 calm breathing timer, a personalized RAG-retrieved CBT exercise with step-by-step instructions, and quick self-guided reset cards.

![Therapy Mode and CBT Protocol](docs/screenshots/therapy-mode.png)

### 12. FastAPI Swagger API Documentation
Interactive OpenAPI documentation at `http://localhost:8000/docs` covering all analysis, monitoring, mood, engine-switching, break-timer, and therapy endpoints.

![FastAPI Swagger API Docs](docs/screenshots/swagger-api-docs.png)

---

## Getting Started

### Prerequisites
- Python 3.10–3.12 (project virtual environment in `files/.venv` uses Python 3.12)
- Modern web browser (Chrome, Edge, Firefox)
- Optional: NVIDIA GPU with CUDA for faster transformer and DeepFace inference
- Optional: Google Gemini API key (free tier supported)

### Setup

1. **Clone the repository:**
   ```bash
   git clone https://github.com/Erenjudas/Regain_clarity.git
   cd Regain_clarity
   ```

2. **Create and configure `.env` inside `files/` (never commit `.env`):**
   ```bash
   cp files/.env.example files/.env
   ```
   Add your optional Gemini key in `files/.env`:
   ```env
   GEMINI_API_KEY=your_gemini_api_key_here
   GEMINI_PRIMARY_MODEL=gemini-2.5-flash
   GEMINI_FALLBACK_MODEL=gemini-2.5-flash-lite
   ```

3. **Run the project (Windows):**
   Double-click or execute `files\start.bat` — it automatically selects `files\.venv\Scripts\python.exe` when present and launches both the FastAPI backend and the frontend server.

   **Manual Startup:**
   ```bash
   # Terminal 1 — Backend (port 8000)
   cd files
   .venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

   # Terminal 2 — Frontend (port 3000)
   cd files/frontend
   ..\.venv\Scripts\python.exe -m http.server 3000
   ```

4. **Open in Browser:**
   - Dashboard: `http://localhost:3000`
   - API Docs: `http://localhost:8000/docs`

### Running Tests

```bash
cd files
.venv\Scripts\python.exe -u tests\test_clarity_backend.py
.venv\Scripts\python.exe -u tests\test_evaluation.py
```

---

## Project File Structure & Explanation

```text
Regain_clarity/
├── docs/
│   └── screenshots/              # UI, evaluation, and API screenshots
├── files/
│   ├── app/
│   │   ├── cv/                   # DeepFace + smile calibration (EmotionDetector)
│   │   ├── data/                 # CBT & digital-wellness protocols (cbt_techniques.txt)
│   │   ├── llm/                  # Gemini 2.5 client + L1/L2 caching
│   │   ├── nlp/                  # Multi-version NLP pipeline (ContentAnalyzer v1/v2/v3)
│   │   ├── ocr/                  # Consent-first local OCR (ScreenMonitor)
│   │   └── rag/                  # ChromaDB + MiniLM CBT retriever
│   ├── extension/                # Chrome/Edge browser extension (manifest, popup, content scripts)
│   ├── frontend/                 # Web dashboard (index.html, styles.css, app.js, streamlit_app.py)
│   ├── tests/
│   │   ├── test_clarity_backend.py  # 5-scenario backend integration & resilience suite
│   │   └── test_evaluation.py       # Labeled NLP harm-detection & edge-case evaluation suite
│   ├── config.py                 # Environment & model configuration
│   ├── main.py                   # FastAPI application entrypoint
│   └── start.bat                 # Windows one-click launcher
├── PROJECT_GUIDE.md              # Detailed module-by-module reference
└── README.md                     # Project overview, setup, evaluation, and limitations
```

---

## Screenshots

| Overview (Cream Theme) | Live Monitoring & Engines |
|---|---|
| ![Overview Cream](docs/screenshots/overview-cream.png) | ![Live Monitoring](docs/screenshots/live-monitoring-engines.png) |

| Content Check (Doomscrolling) | Algorithm Evaluation |
|---|---|
| ![Content Check Doom](docs/screenshots/content-check-doom.png) | ![Algorithm Evaluation](docs/screenshots/algorithm-evaluation.png) |

| Mood Insights | Therapy Mode (CBT RAG) |
|---|---|
| ![Mood Insights](docs/screenshots/mood-insights.png) | ![Therapy Mode](docs/screenshots/therapy-mode.png) |

| Break Timer Popup | Swagger API Docs |
|---|---|
| ![Break Timer](docs/screenshots/break-timer-popup.png) | ![Swagger Docs](docs/screenshots/swagger-api-docs.png) |

---

## Project Evaluation & How to Evaluate

Regain Clarity is evaluated across four layers: **Backend API & Integration**, **NLP Harm & Sentiment**, **OCR & Screen Deduplication**, and **RAG CBT Retrieval**.

### 1. Automated Backend Test Suite
Run the local integration suite against the FastAPI app:
```powershell
cd files
.\.venv\Scripts\python.exe -u tests\test_clarity_backend.py
```
This verifies health endpoints, NLP engine switching (`v1_vader`, `v2_transformer`, `v3_deep`), content analysis, algorithm evaluation scoring, mood tracking, and CBT retrieval.

### 2. How to Evaluate Each Component
- **NLP Pipeline (`ContentAnalyzer`)**: Test with known doomscrolling, rage-bait, misinformation, and calm/positive text samples via `POST /api/analyze` or the **Content Check** tab. Compare latency and classification accuracy across `v1_vader` (sub-5ms), `v2_transformer`, and `v3_deep`.
- **Algorithm Health Score (0–100)**: Feed a sequence of 5–10 mixed or high-arousal posts and verify that the rolling **Algorithm Health Score** drops, the **Algorithm Profile** updates, and the **Stop Consuming** verdict triggers when harmful loops accumulate.
- **Screen OCR (`ScreenMonitor`)**: Run **Scan Screen Once** on a browser feed and verify that navigation chrome (`like`, `comment`, `share`, URLs) is stripped and identical frames are deduplicated via SHA-256 hashing.
- **CV Emotion Detection (`EmotionDetector`)**: Verify webcam sampling under normal and low-light conditions, and confirm graceful fallback to demo mode (`camera_available: false`) when no webcam is connected.
- **CI Workflow**: Every push and pull request to `main` runs `.github/workflows/ci.yml` to verify Python syntax/imports and execute the backend test suite.

---

## Limitations & Failure Modes

1. **OCR Noise & Layout Sensitivity**: Small fonts, overlapping popups, dark-mode low-contrast text, or video-only feeds (e.g., Reels/TikTok without captions) can reduce OCR extraction accuracy.
2. **Sarcasm, Context & Non-English Text**: `v1_vader` and English-trained transformer models (`distilbert-base-uncased-finetuned-sst-2-english`, `toxic-bert`) may misclassify heavy sarcasm, slang, or non-English posts.
3. **Offline / First-Run Model Downloads**: `v2_transformer`, `v3_deep`, and `sentence-transformers/all-MiniLM-L6-v2` require downloading Hugging Face weights on first run. If offline without cached weights, the system falls back to `v1_vader` lexicon scoring.
4. **Webcam & Lighting Constraints**: Facial emotion detection (`DeepFace`) can degrade in poor lighting, extreme head angles, or heavy reflections, and requires user camera permission.
5. **Gemini Coach Rate Limits & API Key**: The optional Gemini coach (`gemini-2.5-flash`) depends on a valid `GEMINI_API_KEY` in `.env` and network access; HTTP 429 rate limits or offline states fall back to deterministic local CBT responses.
6. **Desktop OS Dependencies**: `windows-ocr` (`Windows.Media.Ocr`) and `winotify` desktop toast notifications are Windows-specific; Linux/macOS environments rely on `tesseract`/`rapidocr` and in-app modal alerts.

---

## Security & Privacy Notes
- `.env`, SQLite caches (`*.sqlite3`), and local virtual environments are excluded via `.gitignore` and must never be pushed to GitHub.
- Screen OCR and webcam frames stay local in memory and are never uploaded or saved to disk.


---

## Repository Structure & Vercel Deployment

The project is organized into two standalone folders for independent deployment:

```text
Regain_clarity/
├── frontend/                 # Static web dashboard + browser extension
│   ├── index.html
│   ├── styles.css
│   ├── app.js
│   ├── vercel.json           # Vercel static deployment config
│   └── extension/            # Chrome/Edge MV3 browser extension
│       ├── manifest.json
│       ├── content.js
│       ├── floating-bar.js   # Google Meet-style floating screen-sharing bar
│       ├── background.js
│       └── popup.*
└── backend/                  # FastAPI + NLP/CV/RAG backend
    ├── main.py
    ├── config.py
    ├── requirements.txt
    ├── vercel.json           # Vercel Python deployment config
    ├── app/
    ├── db/
    └── tests/
```

### Deploying to Vercel (Frontend First, Then Backend)

1. **Deploy Frontend**:
   - In Vercel, import the repository and set the **Root Directory** to `frontend`.
   - Framework Preset: **Other** (static).
   - Deploy.
2. **Deploy Backend**:
   - Create a second Vercel project from the same repository and set the **Root Directory** to `backend`.
   - Set any required environment variables (e.g., `GEMINI_API_KEY`) in Vercel Project Settings.
   - Deploy.

---

## Floating Screen-Sharing Control Bar (Browser Extension)

`frontend/extension/floating-bar.js` injects a compact, draggable, Google Meet-style floating toolbar (`z-index: 999999`) into web pages using Shadow DOM, styled with the Regain Clarity design system (`#F5F3EA` Warm Cream, `#FAF6ED` Soft Ivory, `#0B1325` Indigo, `#A9CDBE` Celadon):

- **Drag Handle**: Move the toolbar anywhere on the page.
- **Live Status Indicator**: Shows `"Ready to Share"` when idle or a pulsing red dot + `"Sharing Screen"` when active.
- **Start Sharing**: Calls `navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })` and switches to active mode.
- **Stop Sharing**: Stops all active media tracks (`track.stop()`) and resets the UI to idle.
- **Hide**: Minimizes the bar into an unobtrusive corner pill (`Clarity Share`); click once to restore.
