# Regain Clarity — Complete Project Guide, Architecture & Function Reference

> **Local-first Digital Wellness, Screen OCR Keyword & Algorithm Evaluator, Multi-Version NLP/CV Mood Engine, Daily Screen-Time Break Companion, and CBT Intervention System.**

---

## 1. Problem Statement

Modern social media feeds and short-form video platforms (Instagram Reels, TikTok, YouTube Shorts, X/Twitter) use engagement-maximizing recommendation algorithms. Because high-arousal emotions—**fear, outrage, crisis framing, and hostility**—drive longer watch times and more clicks, users are frequently pulled into **doomscrolling loops**:

1. **Invisible Algorithmic Drift**: Users rarely notice when their feed shifts from neutral or relaxing topics into a steady stream of doom, rage-bait, and unverified claims.
2. **Compounded Emotional Fatigue**: Repeated exposure to negative content elevates stress and subtly pulls mood downward before the user realizes why they feel drained.
3. **Unchecked Daily Screen Time**: Without an explicit personal boundary (for example, *"I will stop using social media after 30 minutes"*), short breaks turn into multi-hour sessions.
4. **Heavy or Intrusive Existing Tools**: Most blockers hard-lock apps without explaining *what* the feed is doing to the user's attention, or rely on cloud telemetry that violates screen privacy.

**Regain Clarity solves this locally and transparently** by:
- Monitoring visible screen text **only when you explicitly turn monitoring on** using local OCR.
- Extracting salient **keywords**, classifying feed **topics**, running **NLP sentiment & harm analysis**, and **evaluating your algorithm** to summarize what you are consuming and tell you clearly when **you have to stop consuming**.
- Correlating content exposure with optional **Computer Vision (CV) facial emotion** readings in a rolling mood tracker.
- Enforcing personal **daily screen-time limits** with a custom break popup (e.g., *"Ashar, you have done your daily screen time — now it's time to break!"*) and native Windows desktop notifications.
- Surfacing evidence-based **CBT interventions** via a local ChromaDB vector store.

---

## 2. Why We Use Each Component & Technology

| Component | Technology Used | Why We Use It |
|---|---|---|
| **Consent-First Screen OCR** | `mss` + `pytesseract` / `rapidocr_onnxruntime` / **Windows WinRT OCR (`Windows.Media.Ocr`)** | Captures visible screen content locally only when monitoring is `active`. Built-in Windows WinRT OCR guarantees out-of-the-box operation on Windows 10/11 even without installing external Tesseract binaries. |
| **Keyword Extraction & Algorithm Evaluation** | `scikit-learn` TF-IDF (`TfidfVectorizer`) + frequency/lexicon weighting | Extracts meaningful n-gram keywords from noisy OCR text (stripping browser UI chrome like *like/share/home*), evaluates what the feed algorithm is pushing, scores algorithm health (`0–100`), and decides whether you should stop consuming. |
| **Multi-Version NLP Pipeline** | `vaderSentiment`, Hugging Face `distilbert-base-uncased-finetuned-sst-2-english`, `unitary/toxic-bert`, regex heuristics | Lets users switch between a sub-5ms CPU lexicon engine (`v1_vader`), a transformer sentiment+toxicity engine (`v2_transformer`), and a hybrid TF-IDF + topic + transformer engine (`v3_deep`). |
| **Multi-Version Computer Vision** | `OpenCV` + `DeepFace` (`opencv`, `ssd`, `mtcnn`, `retinaface`) | Detects facial affect locally without saving video frames. Supporting 4 detector backends lets users trade speed (`opencv`) for high landmark precision (`retinaface`). |
| **Rolling Mood Fusion** | Custom time-window `MoodTracker` (`300s` rolling window) | Smooths noisy individual NLP/CV readings against a personal 6-sample baseline to detect genuine emotional spirals (`mood_drop_pct > 40%` or `compound < -0.35`). |
| **RAG CBT Knowledge Base** | `ChromaDB` + `sentence-transformers/all-MiniLM-L6-v2` | Retrieves grounded cognitive-behavioral techniques (Box Breathing, 5-4-3-2-1 Grounding, Anger Reset, Digital Pause, Thought Reframe) instead of hallucinating generic advice. |
| **Token-Cached Gemini Coach (Optional)** | `google-genai` (`gemini-2.0-flash` + `gemini-1.5-flash-8b` fallback) + L1 LRU + L2 SQLite cache | Rewrites intervention messages and weekly summaries in calm, plain language while spending zero API tokens on repeated states and falling back cleanly offline. |
| **Daily Screen-Time Break Timer** | Thread-safe `BreakTimer` + `winotify` + UI Modal | Lets users commit to a daily social media limit (e.g. *"I will stop using Social Media after X minutes"*) and pops up both a dashboard modal and a Windows toast when time is up. |
| **Multi-Theme Web UI & MV3 Extension** | Vanilla HTML5 / CSS3 Custom Properties / Canvas + Chrome MV3 Extension | Zero build-step frontend with 4 calming/dark themes (`Warm Cream`, `Midnight`, `Calm Sage`, `Soft Dusk`) and an in-browser companion popup. |

---

## 3. System Architecture

```
┌───────────────────────────┐      ┌─────────────────────────────────────┐
│   Screen / Browser Text   │      │         Webcam Feed (Optional)      │
│ • Windows WinRT OCR       │      │ • CV v1: OpenCV Haar/DNN            │
│ • Tesseract / RapidOCR    │      │ • CV v2: OpenCV SSD                 │
│ • Chrome Extension DOM    │      │ • CV v3: MTCNN                      │
│ • Manual Content Check    │      │ • CV v4: RetinaFace                 │
└─────────────┬─────────────┘      └──────────────────┬──────────────────┘
              │                                       │
              ▼                                       ▼
┌─────────────────────────────────┐      ┌───────────────────────────────┐
│   NLP Analyzer (Selectable)     │      │    EmotionDetector (DeepFace) │
│ • v1_vader (Fast Lexicon)       │      └──────────────┬────────────────┘
│ • v2_transformer (DistilBERT +  │                     │
│   toxic-bert + VADER)           │                     │
│ • v3_deep (+ TF-IDF Keywords &  │                     │
│   Feed Topic Classifier)        │                     │
└─────────────┬───────────────────┘                     │
              │                                         │
              ├───────────────────────┬─────────────────┘
              ▼                       ▼
┌──────────────────────────┐   ┌───────────────────────────────┐
│   Algorithm Evaluator    │   │      MoodTracker (300s)       │
│ • Top Recurring Keywords │   │ • Fused CV + NLP Time-Series  │
│ • Algorithm Health (0-100│   │ • Baseline & Spiral Detection │
│ • Consumption Summary    │   └──────────────┬────────────────┘
│ • Stop Consuming Verdict │                  │
└─────────────┬────────────┘                  │
              │                               ▼
              │                 ┌──────────────────────────────┐
              │                 │   RAG Intervention Engine    │
              │                 │ • ChromaDB CBT Retrieval     │
              │                 │ • Cached Gemini Coaching     │
              │                 └──────────────┬───────────────┘
              │                                │
              └───────────────┬────────────────┘
                              ▼
┌────────────────────────────────────────────────────────────────────────┐
│            FastAPI Backend (port 8000) + BreakTimer + Winotify         │
│  • Dashboard UI (port 3000, 4 Themes)                                  │
│  • Daily Screen-Time Modal Popup ("Ashar, time to break!")             │
│  • Native Windows Desktop Toast Notifications                          │
│  • Chrome Extension Popup (files/extension/)                           │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 4. NLP Versions (`files/app/nlp/content_analyzer.py`)

You can switch NLP versions at runtime from the **Live Monitoring** tab (`AI Engine Versions` card) or via `POST /api/engines/nlp`.

| Version ID | Display Name | Models / Techniques Used | Speed | Best For |
|---|---|---|---|---|
| `v1_vader` | **NLP v1 — Fast VADER & Lexicon** | VADER Sentiment + `DOOM_KEYWORDS` + `RAGE_BAIT_PATTERNS` + `TOXIC_LEXICON` + `MISINFO_KEYWORDS` + word-frequency keywords | `< 5 ms` (CPU) | Low-power laptops, offline mode, instant baseline testing without loading PyTorch transformers. |
| `v2_transformer` | **NLP v2 — DistilBERT + Toxic-BERT** | VADER (`45%`) blended with `distilbert-base-uncased-finetuned-sst-2-english` (`55%`) + `unitary/toxic-bert` hostility classifier + frequency keywords | `~30–80 ms` (GPU) | Accurate sarcasm/hostility detection and calibrated sentiment scoring. |
| `v3_deep` *(Default)* | **NLP v3 — Hybrid TF-IDF & Topic Deep Analyzer** | DistilBERT SST-2 + `unitary/toxic-bert` + VADER + `scikit-learn` TF-IDF 1–2 gram keyword extraction + `TOPIC_KEYWORDS` classifier | `~40–100 ms` (GPU) | Screen OCR analysis, extracting meaningful multi-word feed keywords, topic detection, and algorithm evaluation. |

All transformer models degrade gracefully to VADER + lexicon scoring if PyTorch/Transformers are unavailable or model weights cannot be downloaded offline.

---

## 5. Computer Vision (CV) Versions (`files/app/cv/emotion_detector.py`)

You can switch CV face-detection backends at runtime from the **Live Monitoring** tab or via `POST /api/engines/cv`.

| Version ID | Display Name | Detector Backend | Speed | Tradeoff / Best For |
|---|---|---|---|---|
| `opencv` *(Default)* | **CV v1 — OpenCV Haar/DNN + DeepFace** | DeepFace `detector_backend="opencv"` | Very Fast | Default for 5-second background webcam sampling on CPU or RTX 4050. |
| `ssd` | **CV v2 — OpenCV SSD + DeepFace** | DeepFace `detector_backend="ssd"` | Fast | Better face localization under uneven room lighting. |
| `mtcnn` | **CV v3 — MTCNN + DeepFace** | DeepFace `detector_backend="mtcnn"` | Moderate | Cascaded facial landmark detection; handles tilted head angles while scrolling. |
| `retinaface` | **CV v4 — RetinaFace + DeepFace** | DeepFace `detector_backend="retinaface"` | Heavy (GPU) | Highest accuracy face & landmark detection; recommended when CUDA GPU is active. |

**Emotion → Mood Score Mapping (`EMOTION_SCORES`):**
- `happy`: `+1.0`, `surprise`: `+0.3`, `neutral`: `0.0`, `sad`: `-0.6`, `disgust`: `-0.7`, `fear`: `-0.8`, `angry`: `-0.9`.
- **No-Webcam Fallback**: If `cv2.VideoCapture(0)` cannot open a camera, `EmotionDetector._mock_loop()` runs in demo mode and marks `camera_available: false` in the API/UI.

---

## 6. OCR Engines (`files/app/screen/screen_monitor.py`)

`ScreenMonitor.get_ocr_engine()` automatically selects the best available local OCR engine in priority order:
1. **`tesseract`**: Uses `pytesseract` if `tesseract.exe` is found on `PATH`, `CONDA_PREFIX`, or `C:\Program Files\Tesseract-OCR\`.
2. **`rapidocr`**: Uses `rapidocr_onnxruntime` on CPU if installed.
3. **`windows-ocr`**: Uses Windows 10/11 built-in WinRT OCR (`Windows.Media.Ocr.OcrEngine`) via PowerShell `-EncodedCommand` — works out of the box on Windows with zero external installers.

**Privacy Guarantee**: Screenshots are captured in memory via `mss`, never saved to disk permanently, deduplicated by SHA-256 text hash, and **never captured when monitoring is `paused` or `stopped`**.

---

## 7. UI Themes (`files/frontend/styles.css` & `app.js`)

Switchable from the top-right **Theme** dropdown (`localStorage` key `clarityTheme`). Canvas charts automatically re-render using the active theme's CSS custom properties.

| Theme Key | Name | Background (`--cream`) | Card (`--ivory`) | Text (`--indigo`) | Accent Calm (`--celadon`) | Primary CTA (`--gold`) |
|---|---|---|---|---|---|---|
| `cream` *(Default)* | **Warm Cream** | `#F5F3EA` | `#FAF6ED` | `#0B1325` | `#A9CDBE` | `#F2B53A` |
| `dark` | **Midnight Obsidian** | `#0B1120` | `#131C31` | `#F1F5F9` | `#5EEAD4` | `#F59E0B` |
| `sage` | **Calm Sage** | `#ECF2ED` | `#F6FAF6` | `#132A21` | `#6FB59A` | `#E0A12B` |
| `dusk` | **Soft Dusk** | `#181424` | `#231D34` | `#F3EFFA` | `#9ED2C6` | `#F2B53A` |

---

## 8. Complete Reference of All Project Functions & Endpoints

### 8.1 Backend Modules (`files/`)

#### `files/config.py`
- Auto-detects CUDA GPU (`DEVICE = "cuda"` / `"cpu"`, `USE_FP16`), loads `.env`, and sets model IDs (`EMBEDDING_MODEL`, `SENTIMENT_MODEL`, `TOXICITY_MODEL`, `EMOTION_CV_BACKEND`), rolling window constants (`MOOD_WINDOW_SECONDS = 300`, `SPIRAL_THRESHOLD = -0.35`, `ANXIETY_SPIKE_THRESHOLD = 0.40`), and Gemini model names.

#### `files/main.py`
- Initializes FastAPI (`app`), configures CORS, calls `initialize_knowledge_bases()` on `@app.on_event("startup")`, and mounts `router` under `/api`.

#### `files/app/nlp/content_analyzer.py` — `ContentAnalyzer`
- `set_version(version: str) -> dict`: Switches active NLP mode (`v1_vader`, `v2_transformer`, `v3_deep`).
- `get_version_info() -> dict`: Returns active version, description, and all available NLP versions.
- `analyze(text: str, version_override: str | None = None) -> dict`: Runs sentiment, toxicity, doom, rage-bait, misinformation risk, keyword extraction, and topic classification; returns unified scores, `flags`, `is_harmful`, `keywords`, `top_keywords`, `topic`, and `nlp_version`.
- `extract_keywords(text: str, mode: str = "v3_deep", top_k: int = 8) -> list[dict]`: Filters stopwords and social UI chrome, extracts TF-IDF n-grams (`v3_deep`) or weighted word frequencies, and tags each keyword (`doom`, `rage`, `toxic`, `misinfo`, `negative`, `positive`, `neutral`).
- `_tag_keyword(term: str)`, `_classify_topic(text: str, keywords: list[dict])`: Categorizes extracted terms and classifies overall feed topic (`Crisis & Geopolitics`, `Outrage & Drama`, `Health & Misinfo Claims`, `Mental Health & Mood`, `Tech & Productivity`, `Calm & Lifestyle`, `General Social Feed`).
- `_sentiment(text, mode)`, `_toxicity(text, mode)`, `_doom_score(text)`, `_rage_bait_score(text)`, `_misinformation_risk(text)`: Sub-scorers combined into `harm_score = 0.30*toxicity + 0.25*doom + 0.25*rage + 0.20*misinfo`.

#### `files/app/screen/screen_monitor.py` — `ScreenMonitor`
- `get_ocr_engine() -> str`: Detects `"tesseract"`, `"rapidocr"`, `"windows-ocr"`, or `"unavailable"`.
- `capture_screen_text() -> str`: Captures primary display via `mss` and extracts cleaned text using the active OCR engine (`_run_windows_ocr()` for Windows WinRT fallback).
- `analyze_current_screen() -> dict`: Captures screen text, deduplicates unchanged frames via SHA-256 `_hash_text()`, and analyzes with `content_analyzer.analyze()`.
- `start_monitoring(interval_sec)`, `pause_monitoring()`, `resume_monitoring()`, `stop_monitoring()`, `set_interval(interval_sec)`: Lifecycle controls for the background `_monitor_loop()` daemon thread.
- `record_scan(snippet, analysis, mood_state, intervened, source)`: Logs each scan into `_recent_scans` and aggregates keywords, topics, flags, sentiment, and harm scores.
- `get_monitoring_status() -> dict`: Returns monitoring state, duration, counts, OCR engine, recent scans, and `algorithm_evaluation`.
- `get_algorithm_evaluation() -> dict` / `_build_algorithm_evaluation_locked() -> dict`: Computes `top_keywords`, `dominant_topic`, `avg_harm`, `avg_sentiment`, `risk_ratio`, `algorithm_health_score` (`0–100`), `algorithm_profile`, `consumption_summary`, and `stop_consuming` (`should_stop`, `urgency`, `headline`, `reason`).

#### `files/app/cv/emotion_detector.py` — `EmotionDetector`
- `set_backend(backend: str) -> dict`: Switches DeepFace detector backend (`opencv`, `ssd`, `mtcnn`, `retinaface`).
- `get_version_info() -> dict`: Returns active CV backend, camera status, and available CV versions.
- `start()`, `stop()`, `get_latest() -> dict`: Manages background webcam sampling loop (`_loop` -> `_analyze` or `_mock_loop` fallback).

#### `files/app/mood/tracker.py` — `MoodTracker`
- `ingest_cv(emotion, mood_score)` / `ingest_nlp(sentiment_score, label)`: Appends readings and auto-calibrates baseline from first 6 readings.
- `get_state() -> dict`: Computes 5-minute rolling `compound_score`, `dominant_emotion`, `mood_drop_pct`, `trend` (`improving`/`stable`/`declining`), `is_spiraling`, and `history_scores`.
- `get_weekly_insights() -> dict`: Aggregates average, best, worst, CV average, and NLP average.
- `reset_baseline()`: Clears baseline for fresh calibration.

#### `files/app/rag/knowledge_base.py` & `intervention_engine.py`
- `KnowledgeBase.load_text_file()`, `KnowledgeBase.query()`, `KnowledgeBase.add_documents()`, `initialize_knowledge_bases()`: Indexes `files/app/data/cbt_techniques.txt` into ChromaDB using `all-MiniLM-L6-v2`.
- `InterventionEngine.should_intervene(mood_state, content_result) -> bool`: Triggers when spiraling, `compound < -0.35`, `mood_drop > 0.40`, or `harm_score > 0.65`.
- `InterventionEngine.get_intervention(mood_state, content_result) -> dict`: Queries ChromaDB, parses technique card (`_parse_technique`), computes `_severity`, and enriches with Gemini (`generate_intervention_message`, `generate_content_explanation`), or returns `_fallback_intervention()`.

#### `files/app/rag/gemini_client.py`
- `generate_intervention_message()`, `generate_content_explanation()`, `generate_weekly_summary()`, `get_llm_status()`: Compressed free-tier Gemini wrappers backed by `_LRUMemCache` (L1 RAM), `_SQLiteCache` (L2 `db/gemini_cache.sqlite3`), exponential backoff on HTTP 429, and automatic fallback from `gemini-2.0-flash` to `gemini-1.5-flash-8b`.

#### `files/app/utils/desktop_notifier.py` — `DesktopNotifier`
- `send(title, message, tag, cooldown_seconds, actions, bypass_cooldown)`: Sends native Windows toast notifications via `winotify` with cooldown protection and action buttons (`Take a Break`, `Dismiss`).
- `send_risk_alert(flags, harm_score, emotion, explanation, cooldown_seconds)`: Sends user-friendly stress/risk alerts.
- `get_recent(limit=10)`: Returns recent notification history.

#### `files/app/utils/break_timer.py` — `BreakTimer`
- `configure(user_name, limit_minutes, goal_label, active, reset_elapsed)`: Configures personal daily screen-time target (e.g., `Ashar`, `30` min, `Social Media`).
- `start()`, `pause()`, `reset()`, `acknowledge()`, `snooze(extra_minutes=5.0)`, `get_status()`: Tracks elapsed/remaining seconds in a daemon watcher thread and triggers both a Windows toast notification and UI modal payload (`"Ashar, you have done your daily screen time (X min on Social Media) — now it's time to break!"`) when the limit is reached.

---

### 8.2 FastAPI REST Endpoints (`/api/...`)

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Service health & Gemini LLM/cache diagnostics |
| `GET` | `/api/notify/test` | Triggers a test Windows desktop notification |
| `POST` | `/api/analyze/content` | Analyzes text, extracts keywords/topic, ingests NLP mood, records scan |
| `POST` | `/api/intervene` | Full pipeline: NLP + Mood + RAG CBT Intervention |
| `GET` | `/api/mood/state` | Current fused CV + NLP rolling mood state & camera reading |
| `GET` | `/api/mood/weekly` | Weekly stats + Gemini/fallback wellness summary |
| `POST` | `/api/mood/reset-baseline` | Resets mood baseline |
| `GET` | `/api/camera/emotion` | Latest CV facial emotion reading |
| `GET` | `/api/screen/analyze` | Single-shot OCR screen capture + keyword/NLP/CV/algorithm evaluation |
| `POST` | `/api/monitoring/start` | Starts background OCR monitoring loop |
| `POST` | `/api/monitoring/pause` | Pauses background OCR monitoring |
| `POST` | `/api/monitoring/resume` | Resumes paused OCR monitoring |
| `POST` | `/api/monitoring/stop` | Stops OCR monitoring immediately |
| `POST` | `/api/monitoring/interval` | Updates scan interval (`3–60s`) |
| `GET` | `/api/monitoring/status` | Monitoring metrics, recent scans, notifications, and `algorithm_evaluation` |
| `GET` | `/api/algorithm/summary` | Returns extracted keywords, algorithm health score, consumption summary & stop-consuming verdict |
| `GET` | `/api/engines/versions` | Lists active & available NLP, CV, and OCR versions |
| `POST` | `/api/engines/nlp` | Switches NLP version (`v1_vader`, `v2_transformer`, `v3_deep`) |
| `POST` | `/api/engines/cv` | Switches CV backend (`opencv`, `ssd`, `mtcnn`, `retinaface`) |
| `GET` | `/api/break-timer/status` | Returns daily screen-time timer status & popup trigger state |
| `POST` | `/api/break-timer/start` | Starts/updates personal screen-time limit (name, minutes, platform/goal) |
| `POST` | `/api/break-timer/pause` | Pauses screen-time timer |
| `POST` | `/api/break-timer/reset` | Resets elapsed screen time to `00:00` |
| `POST` | `/api/break-timer/snooze` | Adds extra minutes (`default: 5`) and clears modal trigger |
| `POST` | `/api/break-timer/acknowledge` | Dismisses the break-time popup modal |

---

### 8.3 Frontend & Browser Extension Functions

- **Web Dashboard (`files/frontend/index.html`, `app.js`, `styles.css`)**:
  - **Overview**: Hero Monitoring Controls, 4 live metrics, Latest Insight, **Algorithm Evaluation & Consumption Summary** (extracted keywords, health score, stop-consuming banner), **Daily Screen Time & Social Media Limit** card, Trendline chart, Recent Activity, Recommended CBT card.
  - **Live Monitoring**: Start/Pause/Stop/Scan Once, scan interval selector, extracted screen text & keywords, desktop notification log, monitoring history, and **AI Engine Versions** switcher (NLP v1/v2/v3 + CV v1/v2/v3/v4).
  - **Content Check**: Sample presets, manual post analyzer, plain-language explanation, extracted keywords & topic, technical scores.
  - **Mood Insights**: Compound score, camera expression, baseline drop %, stress guard, mood chart, pattern frequency bars, weekly reflection generator.
  - **Therapy Mode**: Interactive 4-4-4 breathing orb, personalized RAG CBT reset, 6 self-guided CBT cards, gentle break reminder.
  - **Break Modal Popup**: Full-screen overlay modal when daily screen time expires (`"Time for a Break, Ashar!"`).
- **Chrome Extension (`files/extension/`)**:
  - `content.js`: Reads visible feed text on active social tabs only when monitoring is active.
  - `background.js`: MV3 service worker syncing with `http://localhost:8000/api`.
  - `popup.html` / `popup.js`: Compact popup for toggling monitoring, viewing session risk/mood charts, and running breathing resets.

---

## 9. How to Use Regain Clarity

### 9.1 Installation & Startup

```powershell
# 1. Navigate to the backend folder
cd files

# 2. Optional: configure Gemini API key in files/.env
copy .env.example .env

# 3. Start both Backend (port 8000) and Frontend (port 3000)
.\start.bat
```

Or run manually in two terminals:
```powershell
# Terminal 1 (Backend)
cd files
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2 (Frontend)
cd files\frontend
..\.venv\Scripts\python.exe -m http.server 3000
```
Open **`http://localhost:3000`** in your browser (API docs at `http://localhost:8000/docs`).

### 9.2 Using Screen OCR & Algorithm Evaluation
1. Go to **Overview** or **Live Monitoring** and click **Start Monitoring** (or **Scan Screen Once**).
2. Regain Clarity captures your visible screen locally via OCR (`windows-ocr`, `tesseract`, or `rapidocr`), extracts top keywords, runs NLP sentiment/toxicity scoring, and updates the **Algorithm Evaluation & Consumption Summary** card.
3. If your feed algorithm trends toward doom/outrage/toxicity, the **Stop Consuming** banner warns you clearly (`"You have to stop consuming this feed now"`) and fires a Windows desktop notification.

### 9.3 Setting Your Daily Social Media Break Reminder
1. On **Overview**, locate **Daily Screen Time & Social Media Limit**.
2. Enter your name (e.g. `Ashar`), your daily limit in minutes (e.g. `30`, or `1` to test), and goal (e.g. `Social Media`).
3. Click **Start Screen Timer**.
4. When the countdown reaches `00:00`, a popup modal appears:
   > *"Ashar, you have done your daily screen time (X min on Social Media) — now it's time to break!"*
   alongside a Windows desktop toast notification. From the popup you can jump directly into **Therapy Mode**, **Snooze 5 min**, or **Dismiss**.

### 9.4 Switching Themes, NLP Versions, and CV Versions
- **Themes**: Use the **Theme** dropdown in the top bar (`Warm Cream`, `Midnight`, `Calm Sage`, `Soft Dusk`).
- **NLP / CV Versions**: Open **Live Monitoring → AI Engine Versions** and select your preferred NLP pipeline (`v1_vader`, `v2_transformer`, `v3_deep`) and CV detector (`opencv`, `ssd`, `mtcnn`, `retinaface`).

### 9.5 Running Automated Tests

```powershell
cd files
.\.venv\Scripts\python.exe tests\test_clarity_backend.py
```


---

## Folder Reorganization & Floating Screen-Sharing Bar

- **Folder Layout**: All backend code (`app/`, `db/`, `tests/`, `main.py`, `config.py`, `requirements.txt`, `vercel.json`) now lives in `backend/`. All frontend assets (`index.html`, `styles.css`, `app.js`, `vercel.json`) and the browser extension (`extension/`) now live in `frontend/`.
- **Floating Screen-Sharing Bar (`frontend/extension/floating-bar.js`)**:
  - Uses Shadow DOM (`#regain-clarity-floating-bar-host`) to isolate styles from host pages.
  - Provides `startSharing()`, `stopSharing()`, drag-and-drop positioning, and a minimized corner pill (`#rc-mini-pill`).
  - Registered in `frontend/extension/manifest.json` under `content_scripts`.
