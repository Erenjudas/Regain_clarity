"""
frontend/streamlit_app.py
Clarity — full demo UI
Run: streamlit run frontend/streamlit_app.py
"""

import json
import re
import time
from html import escape
from datetime import datetime

import plotly.graph_objects as go
import requests
import streamlit as st
import streamlit.components.v1 as components

def clean_card_text(value):
    """Remove accidental raw HTML and keep UI text clean."""
    if value is None:
        return ""
    text = str(value)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("&nbsp;", " ").strip()
    return text

def normalize_therapy_card(card: dict) -> dict:
    """Fix malformed intervention cards where raw_text leaks into technique fields."""
    card = card or {}
    raw = clean_card_text(card.get("raw_text", ""))
    name = clean_card_text(card.get("technique_name", ""))
    duration = clean_card_text(card.get("duration", ""))
    why = clean_card_text(card.get("why", ""))
    steps = card.get("steps", []) or []

    # If parser failed and technique_name contains the full technique block, parse from raw/name.
    source = raw or name
    if "TECHNIQUE:" in source or "DURATION:" in source or "WHY:" in source:
        technique_match = re.search(r"TECHNIQUE:\s*(.*?)(?:\s*DURATION:|$)", source, re.I | re.S)
        duration_match = re.search(r"DURATION:\s*(.*?)(?:\s*WHY:|$)", source, re.I | re.S)
        why_match = re.search(r"WHY:\s*(.*?)(?:\s*1\.|$)", source, re.I | re.S)
        parsed_steps = re.findall(r"(\d+\.\s*.*?)(?=\s*\d+\.|$)", source, re.S)

        if technique_match:
            name = clean_card_text(technique_match.group(1))
        if duration_match:
            duration = clean_card_text(duration_match.group(1))
        if why_match:
            why = clean_card_text(why_match.group(1))
        if parsed_steps:
            steps = [clean_card_text(s) for s in parsed_steps]

    if not name:
        name = "Breathing Exercise"
    if not duration:
        duration = "5 minutes"

    return {
        "headline": clean_card_text(card.get("headline", "Take a short reset. You deserve a calmer moment.")),
        "technique_name": name,
        "duration": duration,
        "why": why,
        "steps": [clean_card_text(s) for s in steps if clean_card_text(s)],
    }

def render_streamlit_card(title: str, card: dict, mode: str = "therapy"):
    """Render cards using native Streamlit components to avoid visible raw HTML."""
    card = normalize_therapy_card(card)
    if mode == "therapy":
        st.success(title)
    else:
        st.warning(title)
    if card.get("headline"):
        st.write(card["headline"])
    st.markdown(f"**{card['technique_name']} · {card['duration']}**")
    if card.get("steps"):
        for step in card["steps"]:
            st.write(step)
    if card.get("why"):
        st.caption(f"💡 {card['why']}")

API_BASE = "http://localhost:8000/api"


# ── Browser / System Notification Helper ──────────────────────────────────────

def browser_notify(title: str, body: str, tag: str = "clarity-notification"):
    """
    Shows a browser notification that appears as a system notification on Windows
    once the user allows notification permission in the browser.

    Note:
    - The Streamlit tab must remain open.
    - The browser may ask for notification permission the first time.
    """
    payload_title = json.dumps(title)
    payload_body = json.dumps(body)
    payload_tag = json.dumps(tag)

    components.html(
        f"""
        <script>
        const title = {payload_title};
        const body = {payload_body};
        const tag = {payload_tag};

        function showClarityNotification() {{
            if (!("Notification" in window)) {{
                console.log("This browser does not support desktop notifications.");
                return;
            }}

            if (Notification.permission === "granted") {{
                new Notification(title, {{
                    body: body,
                    tag: tag,
                    icon: "https://cdn-icons-png.flaticon.com/512/4712/4712109.png"
                }});
            }} else if (Notification.permission !== "denied") {{
                Notification.requestPermission().then(function(permission) {{
                    if (permission === "granted") {{
                        new Notification(title, {{
                            body: body,
                            tag: tag,
                            icon: "https://cdn-icons-png.flaticon.com/512/4712/4712109.png"
                        }});
                    }}
                }});
            }}
        }}

        showClarityNotification();
        </script>
        """,
        height=0,
        width=0,
    )


def safe_html(value) -> str:
    """Escape dynamic text before inserting it inside custom HTML cards."""
    if value is None:
        return ""
    return escape(str(value), quote=True)


def render_html_card(card_type: str, title: str, headline: str, technique_name: str, duration: str, steps: list, why: str):
    """
    Renders a clean HTML card without exposing raw <p> tags if any field is empty
    or contains special characters.
    """
    css_class = "therapy-card" if card_type == "therapy" else "intervention-card"
    title_class = "therapy-title" if card_type == "therapy" else "intervention-title"
    accent = "#6ee7b7" if card_type == "therapy" else "#818cf8"

    steps_html = "".join(
        f'<div class="step-item">{safe_html(step)}</div>'
        for step in (steps or [])
        if str(step).strip()
    )

    why_html = ""
    if why and str(why).strip():
        why_html = f'<p style="color:#64748b; font-size:0.85rem; margin-top:12px">💡 {safe_html(why)}</p>'

    html = (
        f'<div class="{css_class}">'
        f'<div class="{title_class}">{safe_html(title)}</div>'
        f'<p style="color:#94a3b8; margin:8px 0">{safe_html(headline)}</p>'
        f'<p style="color:{accent}; font-weight:600">{safe_html(technique_name)} · {safe_html(duration)}</p>'
        f'{steps_html}'
        f'{why_html}'
        f'</div>'
    )

    st.markdown(html, unsafe_allow_html=True)


# ── Page config ───────────────────────────────────────────────────────────────

st.set_page_config(
    page_title="Clarity",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ── Session State ─────────────────────────────────────────────────────────────

if "last_therapy_reminder" not in st.session_state:
    st.session_state.last_therapy_reminder = time.time()

if "therapy_panel" not in st.session_state:
    st.session_state.therapy_panel = None

if "notifications_enabled_once" not in st.session_state:
    st.session_state.notifications_enabled_once = False

if "last_screen_monitor_ts" not in st.session_state:
    st.session_state.last_screen_monitor_ts = 0.0

if "last_screen_text_hash" not in st.session_state:
    st.session_state.last_screen_text_hash = ""

if "screen_panel" not in st.session_state:
    st.session_state.screen_panel = None


# ── Custom CSS ────────────────────────────────────────────────────────────────

st.markdown("""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;600;700&display=swap');

    html, body, [class*="css"] { font-family: 'Space Grotesk', sans-serif; }

    .main-title {
        font-size: 3rem; font-weight: 700;
        background: linear-gradient(135deg, #6366f1, #8b5cf6, #06b6d4);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        margin-bottom: 0;
    }
    .subtitle { color: #64748b; font-size: 1.1rem; margin-top: 0; }

    .metric-card {
        background: #0f172a; border: 1px solid #1e293b;
        border-radius: 16px; padding: 20px; text-align: center;
    }
    .metric-label { color: #64748b; font-size: 0.85rem; text-transform: uppercase; letter-spacing: 1px; }
    .metric-value { font-size: 2rem; font-weight: 700; color: #e2e8f0; }

    .flag-chip {
        display: inline-block; padding: 4px 12px; border-radius: 20px;
        font-size: 0.8rem; margin: 3px;
        background: #1e293b; color: #e2e8f0; border: 1px solid #334155;
    }
    .intervention-card {
        background: linear-gradient(135deg, #1e1b4b, #0f172a);
        border: 1px solid #6366f1; border-radius: 20px; padding: 24px;
    }
    .therapy-card {
        background: linear-gradient(135deg, #064e3b, #0f172a);
        border: 1px solid #34d399; border-radius: 20px; padding: 24px;
    }
    .intervention-title { color: #818cf8; font-size: 1.3rem; font-weight: 600; }
    .therapy-title { color: #6ee7b7; font-size: 1.3rem; font-weight: 600; }
    .step-item { color: #cbd5e1; padding: 6px 0; border-bottom: 1px solid #1e293b; }

    .harm-low    { color: #22c55e; }
    .harm-medium { color: #f59e0b; }
    .harm-high   { color: #ef4444; }

    .stTextArea textarea { background: #0f172a !important; color: #e2e8f0 !important; border: 1px solid #334155 !important; }
</style>
""", unsafe_allow_html=True)


# ── Header ────────────────────────────────────────────────────────────────────

st.markdown('<p class="main-title">🧠 Clarity</p>', unsafe_allow_html=True)
st.markdown('<p class="subtitle">Real-time mental health + content intelligence for Gen Z</p>', unsafe_allow_html=True)
st.divider()


# ── Sidebar ───────────────────────────────────────────────────────────────────

with st.sidebar:
    st.markdown("### ⚙️ Controls")
    auto_refresh = st.toggle("Auto-refresh mood", value=True)
    refresh_rate = st.slider("Refresh every (s)", 3, 30, 5)
    demo_mode = st.toggle("Demo mode (mock camera)", value=True)
    show_raw = st.toggle("Show raw API response", value=False)

    st.divider()
    if st.button("🔔 Enable Browser Notifications", use_container_width=True):
        browser_notify(
            "Clarity notifications enabled",
            "You will now receive therapy reminders as system/browser notifications.",
            tag="clarity-permission-test",
        )
        st.session_state.notifications_enabled_once = True
        st.success("Browser notification permission requested. Allow it in your browser popup.")

    st.divider()
    st.markdown("### 🧘 Therapy Mode")
    therapy_reminder = st.toggle("Hourly therapy reminder", value=True)
    reminder_minutes = st.number_input(
        "Reminder interval (minutes)",
        min_value=1,
        max_value=120,
        value=60,
        step=1,
        help="Use 60 for real hourly reminders. Use 1 for demo/testing.",
    )

    if st.button("Start Therapy Mode", use_container_width=True, type="primary"):
        try:
            r = requests.get(f"{API_BASE}/therapy/session", timeout=15)
            data = r.json()
            st.session_state.therapy_panel = data

            therapy = data.get("therapy", {})
            browser_notify(
                "Therapy Mode started",
                therapy.get("headline", "Take a few minutes to reset your mind."),
                tag="clarity-therapy-start",
            )

        except requests.exceptions.ConnectionError:
            st.warning("API not reachable. Start backend with: uvicorn main:app --reload")
        except Exception as e:
            st.warning(f"Therapy Mode error: {e}")

    # Hourly system/browser reminder
    if therapy_reminder:
        elapsed_seconds = time.time() - st.session_state.last_therapy_reminder
        reminder_seconds = reminder_minutes * 60

        if elapsed_seconds >= reminder_seconds:
            try:
                r = requests.get(f"{API_BASE}/therapy/reminder", timeout=5)
                reminder = r.json()
                browser_notify(
                    reminder.get("title", "Clarity Therapy Reminder"),
                    reminder.get("body", "Take a 2-minute mental reset."),
                    tag=f"clarity-hourly-{int(time.time())}",
                )
                st.toast("🧘 Therapy reminder sent as browser/system notification.")
                st.session_state.last_therapy_reminder = time.time()
            except Exception:
                browser_notify(
                    "Clarity Therapy Reminder",
                    "Take a 2-minute mental reset. Breathe and relax your shoulders.",
                    tag=f"clarity-hourly-fallback-{int(time.time())}",
                )
                st.session_state.last_therapy_reminder = time.time()


    st.divider()
    st.markdown("### 👁️ Live Screen Monitor")
    live_screen_monitor = st.toggle(
        "Auto-analyze what I am watching",
        value=False,
        help="Reads visible browser/screen text using OCR and analyzes it automatically.",
    )
    screen_interval = st.slider(
        "Screen scan interval (seconds)",
        min_value=3,
        max_value=30,
        value=8,
        step=1,
    )
    show_screen_text = st.toggle("Show extracted screen text", value=False)

    if st.button("Analyze Screen Now", use_container_width=True):
        try:
            r = requests.get(f"{API_BASE}/screen/analyze", timeout=25)
            data = r.json()
            st.session_state.screen_panel = data

            analysis = data.get("analysis") or {}
            flags = analysis.get("flags", [])
            harm = analysis.get("harm_score", 0)

            if flags or harm >= 0.45:
                browser_notify(
                    "Clarity screen insight",
                    f"Detected: {', '.join(flags) if flags else 'Potentially harmful content'} | Harm: {harm:.0%}",
                    tag=f"clarity-screen-manual-{int(time.time())}",
                )
            else:
                browser_notify(
                    "Clarity screen insight",
                    "Current visible content looks mostly safe.",
                    tag=f"clarity-screen-safe-{int(time.time())}",
                )

        except Exception as e:
            st.warning(f"Screen monitor error: {e}")

    st.divider()
    if st.button("🔄 Reset Baseline"):
        try:
            requests.post(f"{API_BASE}/mood/reset-baseline", timeout=3)
            st.success("Baseline reset!")
        except Exception:
            st.warning("API not reachable")

    st.divider()
    st.markdown("### 📊 Weekly Report")
    if st.button("Generate Insights"):
        try:
            r = requests.get(f"{API_BASE}/mood/weekly", timeout=3)
            w = r.json()
            st.metric("Average Mood", f"{w.get('average_mood', 0):.2f}")
            st.metric("Best Reading", f"{w.get('best_reading', 0):.2f}")
            st.metric("Worst Reading", f"{w.get('worst_reading', 0):.2f}")
            if w.get("gemini_summary"):
                st.info(w.get("gemini_summary"))
        except Exception:
            st.warning("API not reachable")


# ── Main layout ───────────────────────────────────────────────────────────────

col_left, col_right = st.columns([1, 1], gap="large")


# ── LEFT: Content Analyzer + Therapy Panel ────────────────────────────────────

with col_left:
    st.markdown("### 📱 Content Feed Analyzer")

    SAMPLE_POSTS = {
        "😊 Normal post": "Just had the best coffee this morning! Feeling great.",
        "😰 Doom content": "Climate collapse is accelerating faster than scientists predicted. We're running out of time and nothing is being done. It's too late.",
        "😡 Rage-bait": "BREAKING: Government EXPOSED hiding the TRUTH! Share before it's DELETED. They don't want you to see this!",
        "⚠️  Misinformation": "Scientists don't want you to know: this common fruit CURES cancer. Big Pharma confirmed this in secret documents.",
        "😔 Negative spiral": "Everything is falling apart. No one cares. The world is getting worse every day and there's nothing anyone can do.",
        "✍️  Custom post": "",
    }

    selected = st.selectbox("Pick a sample post or write your own:", list(SAMPLE_POSTS.keys()))
    default_text = SAMPLE_POSTS[selected]

    content_text = st.text_area(
        "Post content:",
        value=default_text,
        height=120,
        placeholder="Paste any social media post here...",
    )

    analyze_btn = st.button("🔍 Analyze Content", use_container_width=True, type="primary")

    if analyze_btn and content_text.strip():
        with st.spinner("Analyzing..."):
            try:
                r = requests.post(
                    f"{API_BASE}/intervene",
                    json={"text": content_text},
                    timeout=15,
                )
                data = r.json()

                content = data.get("content", {})
                mood = data.get("mood", {})

                harm = content.get("harm_score", 0)
                harm_class = "harm-low" if harm < 0.35 else "harm-medium" if harm < 0.65 else "harm-high"
                harm_label = "✅ Safe" if harm < 0.35 else "⚠️ Moderate" if harm < 0.65 else "🚨 Harmful"

                st.markdown(f"""
                <div class="metric-card" style="margin: 12px 0">
                    <div class="metric-label">Harm Score</div>
                    <div class="metric-value {harm_class}">{harm:.0%} — {harm_label}</div>
                </div>
                """, unsafe_allow_html=True)

                flags = content.get("flags", [])
                if flags:
                    st.markdown("**Detected signals:**")
                    chips = " ".join([f'<span class="flag-chip">{f}</span>' for f in flags])
                    st.markdown(chips, unsafe_allow_html=True)
                else:
                    st.markdown("✅ No harmful signals detected")

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Toxicity", f"{content.get('toxicity', 0):.0%}")
                c2.metric("Doom", f"{content.get('doom_score', 0):.0%}")
                c3.metric("Rage-bait", f"{content.get('rage_bait_score', 0):.0%}")
                c4.metric("Misinfo Risk", f"{content.get('misinfo_risk', 0):.0%}")

                sent = content.get("sentiment_label", "NEUTRAL")
                score = content.get("sentiment_score", 0)
                emoji = "😊" if sent == "POSITIVE" else "😔" if sent == "NEGATIVE" else "😐"
                st.info(f"**Sentiment:** {emoji} {sent} ({score:+.2f})")

                if data.get("intervene") and data.get("intervention"):
                    iv = data["intervention"]

                    browser_notify(
                        "Clarity intervention triggered",
                        iv.get("headline", "A quick reset may help right now."),
                        tag=f"clarity-intervention-{int(time.time())}",
                    )

                    st.markdown("---")
                    render_streamlit_card("🧘 Intervention Triggered", iv, mode="intervention")

                if show_raw:
                    st.json(data)

            except requests.exceptions.ConnectionError:
                st.error("⚠️ API not running. Start it with: `uvicorn main:app --reload`")
            except Exception as e:
                st.error(f"Error: {e}")


    if st.session_state.screen_panel:
        st.markdown("---")
        st.markdown("### 👁️ Live Screen Insight")

        screen_data = st.session_state.screen_panel
        analysis = screen_data.get("analysis") or {}
        reaction = screen_data.get("reaction") or {}
        intervention = screen_data.get("intervention") or {}

        if not analysis:
            st.warning(screen_data.get("message", "No readable screen content detected."))
        else:
            harm = analysis.get("harm_score", 0)
            harm_class = "harm-low" if harm < 0.35 else "harm-medium" if harm < 0.65 else "harm-high"
            harm_label = "✅ Safe" if harm < 0.35 else "⚠️ Moderate" if harm < 0.65 else "🚨 Harmful"

            st.markdown(f"""
            <div class="metric-card" style="margin: 12px 0">
                <div class="metric-label">Visible Screen Harm Score</div>
                <div class="metric-value {harm_class}">{harm:.0%} — {harm_label}</div>
            </div>
            """, unsafe_allow_html=True)

            flags = analysis.get("flags", [])
            if flags:
                chips = " ".join([f'<span class="flag-chip">{f}</span>' for f in flags])
                st.markdown("**Detected screen signals:**", unsafe_allow_html=True)
                st.markdown(chips, unsafe_allow_html=True)
            else:
                st.success("No strong harmful signals detected in the visible post/text.")

            s1, s2, s3, s4 = st.columns(4)
            s1.metric("Toxicity", f"{analysis.get('toxicity', 0):.0%}")
            s2.metric("Doom", f"{analysis.get('doom_score', 0):.0%}")
            s3.metric("Rage-bait", f"{analysis.get('rage_bait_score', 0):.0%}")
            s4.metric("Misinfo", f"{analysis.get('misinfo_risk', 0):.0%}")

            st.info(
                f"Your reaction: {reaction.get('camera_emotion', 'neutral').title()} | "
                f"Mood {reaction.get('compound_mood', 0):+.2f} | "
                f"Trend: {reaction.get('trend', 'stable')}"
            )

            if show_screen_text:
                st.text_area(
                    "Extracted visible screen text",
                    screen_data.get("screen_text", ""),
                    height=160,
                )

            if screen_data.get("intervene") and intervention:
                render_streamlit_card("🧘 Screen-Based Intervention", intervention, mode="intervention")


    if st.session_state.therapy_panel:
        st.markdown("---")
        data = st.session_state.therapy_panel
        therapy = data.get("therapy", {})

        render_streamlit_card("🧘 Therapy Mode", therapy, mode="therapy")


# ── RIGHT: Live Mood Dashboard ────────────────────────────────────────────────

with col_right:
    st.markdown("### 📈 Live Mood Dashboard")

    mood_placeholder = st.empty()
    chart_placeholder = st.empty()
    camera_placeholder = st.empty()

    def render_mood(mood_data: dict, camera_data: dict):
        mood = mood_data.get("mood", {})
        camera = mood_data.get("camera", camera_data)

        compound = mood.get("compound_score", 0.0)
        emotion = mood.get("dominant_emotion", "neutral")
        trend = mood.get("trend", "stable")
        spiraling = mood.get("is_spiraling", False)
        drop_pct = mood.get("mood_drop_pct", 0.0)
        scores = mood.get("history_scores", [])

        bar_color = "#22c55e" if compound > 0.2 else "#ef4444" if compound < -0.2 else "#f59e0b"
        mood_emoji = "😊" if compound > 0.3 else "😔" if compound < -0.3 else "😰" if spiraling else "😐"

        with mood_placeholder.container():
            m1, m2, m3 = st.columns(3)
            m1.metric("Mood Score", f"{compound:+.2f}", delta=f"{trend}")
            m2.metric("Expression", f"{mood_emoji} {emotion.title()}")
            m3.metric("Mood Drop", f"{drop_pct:.0%}")

            if spiraling:
                browser_notify(
                    "Clarity mood alert",
                    "Your mood seems to be dropping. Try a quick Therapy Mode reset.",
                    tag=f"clarity-spiral-{int(time.time())}",
                )
                st.error("🚨 **Spiral detected** — an intervention has been triggered")
            elif drop_pct > 0.3:
                st.warning("⚠️ Mood is declining — consider a short break")
            else:
                st.success("✅ Mood is stable")

        if len(scores) > 1:
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                y=scores,
                mode="lines+markers",
                line=dict(color=bar_color, width=2),
                fill="tozeroy",
                fillcolor="rgba(99,102,241,0.1)",
                name="Mood",
            ))
            fig.add_hline(y=0, line_dash="dash", line_color="#334155")
            fig.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                height=200,
                margin=dict(l=0, r=0, t=10, b=0),
                xaxis=dict(showgrid=False, showticklabels=False),
                yaxis=dict(
                    range=[-1.1, 1.1],
                    gridcolor="#1e293b",
                    tickfont=dict(color="#64748b"),
                ),
                showlegend=False,
            )
            chart_placeholder.plotly_chart(fig, use_container_width=True, key=f"chart_{time.time()}")

        with camera_placeholder.container():
            st.markdown(
                f"📸 **Camera:** {camera.get('emotion','—').title()} "
                f"(score: {camera.get('mood_score', 0):+.2f})"
            )

    def run_screen_monitor_once():
        """Run one automatic screen scan when enabled and interval has passed."""
        if not live_screen_monitor:
            return

        if time.time() - st.session_state.last_screen_monitor_ts < screen_interval:
            return

        try:
            sr = requests.get(f"{API_BASE}/screen/analyze", timeout=25)
            screen_data = sr.json()
            st.session_state.screen_panel = screen_data
            st.session_state.last_screen_monitor_ts = time.time()

            analysis = screen_data.get("analysis") or {}
            changed = screen_data.get("changed", False)

            if changed and analysis:
                flags = analysis.get("flags", [])
                harm = analysis.get("harm_score", 0)
                reaction = screen_data.get("reaction", {})

                if flags or harm >= 0.45:
                    browser_notify(
                        "Clarity detected risky content",
                        f"{', '.join(flags) if flags else 'Potentially harmful post'} | Harm: {harm:.0%} | Reaction: {reaction.get('camera_emotion', 'neutral')}",
                        tag=f"clarity-screen-auto-{int(time.time())}",
                    )
        except Exception:
            # Keep the dashboard alive even if OCR/Tesseract is not ready yet.
            pass

    if auto_refresh:
        for _ in range(200):
            try:
                r = requests.get(f"{API_BASE}/mood/state", timeout=5)
                render_mood(r.json(), {})
            except Exception:
                mood_placeholder.warning("API not connected — start the backend server")

            run_screen_monitor_once()

            time.sleep(refresh_rate)
            st.rerun()
    else:
        if st.button("🔄 Refresh Mood", use_container_width=True):
            try:
                r = requests.get(f"{API_BASE}/mood/state", timeout=5)
                render_mood(r.json(), {})
                run_screen_monitor_once()
            except Exception:
                st.warning("API not connected")


# ── Footer ────────────────────────────────────────────────────────────────────

st.divider()
st.markdown(
    "<center style='color:#334155; font-size:0.8rem'>"
    "Clarity · Built for Gen Z mental wellness · Hackathon 2025"
    "</center>",
    unsafe_allow_html=True,
)
