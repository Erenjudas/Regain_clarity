/**
 * Regain Clarity — Editorial Digital Wellness Web Application
 * Connects directly to the FastAPI backend on http://localhost:8000/api.
 * Unwraps uniform { status, data, cached, model_used, error } responses.
 * Never fabricates monitoring status, insights, or chart history.
 */

const API_BASE = 'http://localhost:8000/api';

const PRESETS = {
  calm: 'Enjoying a quiet morning walk before work. Grateful for fresh air and a slower pace today.',
  rage: 'BREAKING: Secret documents EXPOSED hiding the truth! Share this immediately before it gets DELETED! How dare they lie to us!',
  doom: 'Climate scientists warn collapse is irreversible and food systems will crash within years. Chaos and extinction are guaranteed.',
  misinfo: "Doctors and scientists don't want you to know: this secret natural cure works in 48 hours and mainstream media is hiding it."
};

const PRACTICE_GUIDES = {
  grounding: {
    title: '5-4-3-2-1 Sensory Grounding',
    why: 'Brings attention out of reactive scrolling and back into your physical surroundings.',
    steps: [
      'Notice 5 things you can see around you right now.',
      'Touch 4 textures near you (desk, fabric, cup).',
      'Listen for 3 distinct sounds in your environment.',
      'Take 2 slow breaths and notice 1 calming thought.'
    ]
  },
  reframing: {
    title: 'Thought Reframing',
    why: 'Separates sensational online framing from your real-world safety and priorities.',
    steps: [
      'Name the emotion the post triggered (anger, fear, urgency).',
      'Ask: Is this happening directly around me right now?',
      'Replace absolute words ("always", "doomed") with balanced facts.'
    ]
  },
  'digital-pause': {
    title: '5-Minute Digital Pause',
    why: 'Interrupts rapid dopamine-driven scrolling so your nervous system can settle.',
    steps: [
      'Set your phone or mouse down for five minutes.',
      'Look at a distant point across the room or outside a window.',
      'Decide intentionally whether you want to return to that feed.'
    ]
  },
  'anger-reset': {
    title: 'Anger & Tension Reset',
    why: 'Outrage-driven posts trigger physical tension; releasing it restores clarity.',
    steps: [
      'Unclench your jaw and drop your shoulders away from your ears.',
      'Exhale slowly for 6 seconds—longer than your inhale.',
      'Wait before replying or sharing anything while heated.'
    ]
  },
  'misinfo-check': {
    title: 'Pause & Source Check',
    why: 'Urgent "share before deleted" claims are designed to bypass critical thinking.',
    steps: [
      'Notice if the post demands immediate sharing or outrage.',
      'Look for a named primary source rather than anonymous claims.',
      'Give yourself permission to scroll past without absorbing the claim.'
    ]
  },
  'mood-recovery': {
    title: 'Mood Recovery Break',
    why: 'Small physical resets counter emotional fatigue from heavy feeds.',
    steps: [
      'Stand up, roll your shoulders, and stretch your arms.',
      'Drink a glass of water away from your screen.',
      'Switch to something restorative or neutral when you return.'
    ]
  }
};

const state = {
  monitoring: null,
  mood: null,
  camera: null,
  engines: null,
  breakTimer: null,
  breakTickTimer: null,
  lastContent: null,
  lastIntervention: null,
  pollTimer: null,
  durationTimer: null,
  breatheTimer: null,
  breatheRunning: false
};

const VALID_THEMES = ['cream', 'dark', 'sage', 'dusk'];

function applyTheme(theme) {
  const chosen = VALID_THEMES.includes(theme) ? theme : 'cream';
  document.documentElement.setAttribute('data-theme', chosen);
  localStorage.setItem('clarityTheme', chosen);
  const sel = document.getElementById('theme-select');
  if (sel && sel.value !== chosen) sel.value = chosen;
  renderOverviewCharts();
  renderMoodView();
}

function renderKeywordChips(container, keywords) {
  if (!container) return;
  const list = Array.isArray(keywords) ? keywords : [];
  if (!list.length) {
    container.innerHTML = '';
    return;
  }
  container.innerHTML = list
    .map((kw) => {
      const word = typeof kw === 'string' ? kw : kw.word;
      const cat = typeof kw === 'string' ? 'neutral' : kw.category || 'neutral';
      const cnt = typeof kw === 'object' && kw.count ? `<span class="kw-count">×${kw.count}</span>` : '';
      return `<span class="kw-chip kw-${escapeHtml(cat)}">${escapeHtml(word)}${cnt}</span>`;
    })
    .join('');
}

/* ── Helpers ─────────────────────────────────────────────────────────────── */

async function apiFetch(path, options = {}, timeoutMs = 10000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}${path}`, {
      ...options,
      signal: controller.signal
    });
    const json = await res.json();
    if (!res.ok || json.status === 'error') {
      throw new Error(json.error || json.detail || `Server returned ${res.status}`);
    }
    return json.data !== undefined ? json.data : json;
  } finally {
    clearTimeout(timer);
  }
}

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

function showToast(title, body) {
  const stack = document.getElementById('toast-stack');
  if (!stack) return;
  const card = document.createElement('div');
  card.className = 'toast-card';
  card.innerHTML = `<div class="toast-title">${title}</div><div class="toast-body">${body}</div>`;
  stack.appendChild(card);
  setTimeout(() => {
    card.remove();
  }, 4500);
}

function switchView(viewName) {
  document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
  const target = document.getElementById(`view-${viewName}`);
  if (target) target.classList.add('active');

  document.querySelectorAll('.nav-btn').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === viewName);
  });

  if (viewName === 'mood') renderMoodView();
  if (viewName === 'overview') renderOverviewCharts();
}

/* ── Plain-Language Signal Translators ───────────────────────────────────── */

function describeContentSignals(c, m) {
  const items = [];
  if (c.toxicity > 0.05) {
    items.push({
      title: 'Harmful language',
      val: c.toxicity,
      meaning: 'Contains hostile, insulting, or aggressive phrasing.',
      why: 'Repeated exposure to hostility raises stress and emotional fatigue.',
      action: 'Consider muting or stepping away from this thread.'
    });
  }
  if (c.doom_score > 0.05) {
    items.push({
      title: 'Fear-heavy content',
      val: c.doom_score,
      meaning: 'Uses crisis or catastrophe framing that heightens worry.',
      why: 'Doom-focused posts can leave you feeling helpless or overwhelmed.',
      action: 'Balance this with grounded, local news or take a short pause.'
    });
  }
  if (c.rage_bait_score > 0.05) {
    items.push({
      title: 'Outrage triggers',
      val: c.rage_bait_score,
      meaning: 'Emotionally charged or urgent wording designed to spark frustration.',
      why: 'Feeds reward anger with engagement, pulling focus away from your calm.',
      action: 'Pause before reacting or sharing.'
    });
  }
  if (c.misinfo_risk > 0.05) {
    items.push({
      title: 'Unverified claims',
      val: c.misinfo_risk,
      meaning: 'Includes patterns common in sensational or unverified claims.',
      why: 'Urgent "hidden truth" framing often bypasses careful verification.',
      action: 'Check a trusted primary source before accepting it.'
    });
  }
  if ((c.sentiment_score || 0) < -0.15) {
    items.push({
      title: 'Negative tone',
      val: Math.min(1, Math.abs(c.sentiment_score)),
      meaning: 'The overall emotional tone leans strongly negative.',
      why: 'Strings of negative posts can gradually pull your mood down.',
      action: 'Notice how you feel and consider switching to calmer content.'
    });
  }
  if (m && (m.mood_drop_pct || 0) > 0.2) {
    items.push({
      title: 'Mood declining',
      val: Math.min(1, m.mood_drop_pct),
      meaning: 'Your recent readings dipped below your starting baseline.',
      why: 'Early awareness helps you reset before fatigue builds.',
      action: 'Try a 2-minute breathing break in Therapy Mode.'
    });
  }
  return items.sort((a, b) => b.val - a.val);
}

/* ── Backend Sync ────────────────────────────────────────────────────────── */

async function syncAll() {
  const healthPill = document.getElementById('backend-health-pill');
  const offlineBanner = document.getElementById('offline-banner');

  try {
    await apiFetch('/health', {}, 3500);
    healthPill.textContent = 'Service Connected';
    offlineBanner.classList.add('hidden');
  } catch (err) {
    healthPill.textContent = 'Service Offline';
    offlineBanner.classList.remove('hidden');
    return;
  }

  try {
    const [monData, moodData, timerData, engineData] = await Promise.all([
      apiFetch('/monitoring/status', {}, 5000),
      apiFetch('/mood/state', {}, 5000),
      apiFetch('/break-timer/status', {}, 5000).catch(() => null),
      apiFetch('/engines/versions', {}, 5000).catch(() => null)
    ]);
    state.monitoring = monData;
    state.mood = moodData.mood || null;
    state.camera = moodData.camera || null;
    if (timerData) state.breakTimer = timerData;
    if (engineData) state.engines = engineData;
    renderAll();
  } catch (err) {
    console.warn('Sync warning:', err.message);
  }
}

/* ── Renderers ───────────────────────────────────────────────────────────── */

function renderAll() {
  renderMonitoringState();
  renderOverview();
  renderAlgorithmEvaluation();
  renderBreakTimer();
  renderEngineSelectors();
  renderMoodView();
}

function renderMonitoringState() {
  const mon = state.monitoring;
  if (!mon) return;

  const status = mon.status || 'stopped';
  const label = status === 'active' ? 'Monitoring Active' : status === 'paused' ? 'Monitoring Paused' : 'Monitoring Stopped';

  const gDot = document.getElementById('global-monitor-dot');
  const gText = document.getElementById('global-monitor-text');
  gDot.className = `status-dot ${status === 'active' ? 'active' : status === 'paused' ? 'paused' : ''}`;
  gText.textContent = label;

  // Overview hero control
  document.getElementById('ov-monitor-state').textContent = status.charAt(0).toUpperCase() + status.slice(1);
  document.getElementById('ov-monitor-hint').textContent =
    status === 'active'
      ? "We're checking visible content for patterns that may increase stress."
      : status === 'paused'
      ? 'Your screen is not being monitored while paused.'
      : 'Your screen is not being monitored while stopped. Turn monitoring on when you want active protection.';

  document.getElementById('ov-btn-start').classList.toggle('hidden', status === 'active' || status === 'paused');
  document.getElementById('ov-btn-pause').classList.toggle('hidden', status !== 'active');
  document.getElementById('ov-btn-resume').classList.toggle('hidden', status !== 'paused');
  document.getElementById('ov-btn-stop').disabled = status === 'stopped';

  // Live Monitoring page
  const chip = document.getElementById('mon-status-chip');
  chip.textContent = status.charAt(0).toUpperCase() + status.slice(1);
  chip.className = `state-chip ${status === 'active' ? 'elevated' : status === 'paused' ? 'calm' : ''}`;

  document.getElementById('mon-engine-info').textContent = `Local OCR engine: ${mon.ocr_engine || 'ready'}`;
  document.getElementById('mon-duration').textContent = formatDuration(mon.active_duration_sec);
  document.getElementById('mon-scanned').textContent = String(mon.posts_scanned || 0);
  document.getElementById('mon-risks').textContent = String(mon.risk_detections || 0);
  document.getElementById('mon-interventions').textContent = String(mon.intervention_count || 0);

  document.getElementById('mon-btn-start').textContent = status === 'paused' ? 'Resume Monitoring' : 'Start Monitoring';
  document.getElementById('mon-btn-start').disabled = status === 'active';
  document.getElementById('mon-btn-pause').disabled = status !== 'active';
  document.getElementById('mon-btn-stop').disabled = status === 'stopped';

  const scans = mon.recent_scans || [];
  const notifs = mon.recent_notifications || [];

  // Monitoring history list
  const histEmpty = document.getElementById('mon-history-empty');
  const histList = document.getElementById('mon-history-list');
  if (!scans.length) {
    histEmpty.classList.remove('hidden');
    histList.classList.add('hidden');
  } else {
    histEmpty.classList.add('hidden');
    histList.classList.remove('hidden');
    histList.innerHTML = scans
      .map((s) => {
        const timeStr = new Date(s.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
        const riskText = s.risk_level === 'high' ? 'Take a Pause' : s.risk_level === 'moderate' ? 'Elevated' : 'Calm';
        return `
          <li class="activity-item">
            <div>
              <div class="activity-snippet">${escapeHtml(s.snippet)}</div>
              <div class="activity-meta">${timeStr} · ${s.source}</div>
            </div>
            <span class="state-chip ${s.risk_level === 'high' ? 'pause' : s.risk_level === 'moderate' ? 'elevated' : 'calm'}">${riskText} (${Math.round(s.harm_score * 100)}%)</span>
          </li>
        `;
      })
      .join('');
  }

  // Notifications list
  const notifEmpty = document.getElementById('mon-notif-empty');
  const notifList = document.getElementById('mon-notif-list');
  if (!notifs.length) {
    notifEmpty.classList.remove('hidden');
    notifList.classList.add('hidden');
  } else {
    notifEmpty.classList.add('hidden');
    notifList.classList.remove('hidden');
    notifList.innerHTML = notifs
      .map((n) => {
        const timeStr = new Date(n.ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        return `
          <li class="activity-item">
            <div>
              <div class="activity-snippet">${escapeHtml(n.title)}</div>
              <div class="activity-meta">${escapeHtml(n.message)}</div>
            </div>
            <span class="activity-meta">${timeStr}</span>
          </li>
        `;
      })
      .join('');
  }
}

function renderOverview() {
  const mon = state.monitoring || {};
  const mood = state.mood || {};

  document.getElementById('ov-stat-scanned').textContent = String(mon.posts_scanned || 0);
  document.getElementById('ov-stat-risks').textContent = String(mon.risk_detections || 0);
  document.getElementById('ov-stat-duration').textContent = formatDuration(mon.active_duration_sec || 0);

  const compound = Number(mood.compound_score || 0);
  const wellbeingEl = document.getElementById('ov-stat-mood');
  const wellbeingChip = document.getElementById('ov-wellbeing-chip');
  const moodSubEl = document.getElementById('ov-stat-mood-sub');
  const cam = state.camera || {};
  if (moodSubEl && cam.emotion) {
    const emoLabel = cam.emotion.charAt(0).toUpperCase() + cam.emotion.slice(1);
    moodSubEl.textContent = cam.smile_detected
      ? `Live camera: ${emoLabel} (Smile detected)`
      : `Live camera: ${emoLabel}`;
  }
  if (!mood.window_entries) {
    wellbeingEl.textContent = 'Waiting';
    wellbeingChip.textContent = 'No readings yet';
    wellbeingChip.className = 'state-chip';
  } else if (mood.is_spiraling || compound < -0.25) {
    wellbeingEl.textContent = 'Take a Pause';
    wellbeingChip.textContent = 'Stress pattern';
    wellbeingChip.className = 'state-chip pause';
  } else if (compound < 0.05) {
    wellbeingEl.textContent = 'Balanced';
    wellbeingChip.textContent = 'Steady';
    wellbeingChip.className = 'state-chip calm';
  } else {
    wellbeingEl.textContent = 'Calm';
    wellbeingChip.textContent = 'Positive';
    wellbeingChip.className = 'state-chip calm';
  }

  // Overview activity list
  const scans = (mon.recent_scans || []).slice(0, 4);
  const actEmpty = document.getElementById('ov-activity-empty');
  const actList = document.getElementById('ov-activity-list');
  if (!scans.length) {
    actEmpty.classList.remove('hidden');
    actList.classList.add('hidden');
  } else {
    actEmpty.classList.add('hidden');
    actList.classList.remove('hidden');
    actList.innerHTML = scans
      .map((s) => `
        <li class="activity-item">
          <div class="activity-snippet">${escapeHtml(s.snippet)}</div>
          <span class="state-chip ${s.risk_level === 'high' ? 'pause' : s.risk_level === 'moderate' ? 'elevated' : 'calm'}">${Math.round(s.harm_score * 100)}%</span>
        </li>
      `)
      .join('');
  }

  renderOverviewCharts();
}

function renderAlgorithmEvaluation() {
  const algo = state.monitoring && state.monitoring.algorithm_evaluation;
  const emptyEl = document.getElementById('ov-algo-empty');
  const bodyEl = document.getElementById('ov-algo-body');
  const healthChip = document.getElementById('ov-algo-health');
  if (!algo || !emptyEl || !bodyEl) return;

  const score = Number(algo.algorithm_health_score ?? 100);
  healthChip.textContent = `Health: ${score}/100`;
  healthChip.className = `state-chip ${score <= 45 ? 'pause' : score <= 70 ? 'elevated' : 'calm'}`;

  if (!algo.total_evaluated) {
    emptyEl.classList.remove('hidden');
    bodyEl.classList.add('hidden');
    return;
  }

  emptyEl.classList.add('hidden');
  bodyEl.classList.remove('hidden');
  document.getElementById('ov-algo-summary').textContent = algo.consumption_summary || '';
  document.getElementById('ov-algo-meta').textContent =
    `Algorithm Profile: ${algo.algorithm_profile} · Topic: ${algo.dominant_topic} · Avg Sentiment: ${Number(algo.avg_sentiment || 0).toFixed(2)}`;
  renderKeywordChips(document.getElementById('ov-algo-keywords'), algo.top_keywords || []);

  const stop = algo.stop_consuming || {};
  const banner = document.getElementById('ov-stop-banner');
  banner.className = `stop-banner ${stop.urgency || 'none'}`;
  document.getElementById('ov-stop-title').textContent = stop.headline || 'Feed looks manageable';
  document.getElementById('ov-stop-desc').textContent = stop.reason || '';
}

function renderBreakTimer() {
  const bt = state.breakTimer;
  if (!bt) return;

  const chip = document.getElementById('bt-status-chip');
  const elapsedEl = document.getElementById('bt-elapsed');
  const remEl = document.getElementById('bt-remaining');
  const fillEl = document.getElementById('bt-progress-fill');
  const promiseEl = document.getElementById('bt-promise-text');
  const btnStart = document.getElementById('bt-btn-start');
  const btnPause = document.getElementById('bt-btn-pause');

  if (chip) {
    chip.textContent = bt.triggered ? 'Limit Reached' : bt.active ? 'Running' : 'Paused';
    chip.className = `state-chip ${bt.triggered ? 'pause' : bt.active ? 'elevated' : ''}`;
  }
  if (elapsedEl) elapsedEl.textContent = formatDuration(bt.elapsed_sec || 0);
  if (remEl) remEl.textContent = formatDuration(bt.remaining_sec || 0);
  if (fillEl) fillEl.style.width = `${Math.min(100, Math.max(0, bt.progress_pct || 0))}%`;
  if (promiseEl) {
    promiseEl.textContent = `Goal (${bt.user_name}): "I will stop using ${bt.goal_label} after ${bt.limit_minutes} minutes."`;
  }
  if (btnStart) {
    btnStart.textContent = bt.active ? 'Update Limit' : bt.elapsed_sec > 0 ? 'Resume Timer' : 'Start Screen Timer';
  }
  if (btnPause) btnPause.disabled = !bt.active;

  // Show Break Modal Popup when limit is reached and not acknowledged
  const modal = document.getElementById('break-modal-backdrop');
  if (modal) {
    if (bt.triggered && !bt.acknowledged) {
      document.getElementById('break-modal-title').textContent = bt.popup_title || `Time for a Break, ${bt.user_name}!`;
      document.getElementById('break-modal-msg').textContent = bt.popup_message || '';
      modal.classList.remove('hidden');
    } else {
      modal.classList.add('hidden');
    }
  }
}

function renderEngineSelectors() {
  const eng = state.engines;
  if (!eng) return;

  const nlpSel = document.getElementById('nlp-version-select');
  const cvSel = document.getElementById('cv-version-select');
  const chip = document.getElementById('engine-active-chip');
  const nlpHint = document.getElementById('nlp-version-hint');
  const cvHint = document.getElementById('cv-version-hint');

  if (eng.nlp && nlpSel) {
    nlpSel.value = eng.nlp.active;
    if (nlpHint && eng.nlp.details) nlpHint.textContent = eng.nlp.details.description;
  }
  if (eng.cv && cvSel) {
    cvSel.value = eng.cv.active;
    if (cvHint && eng.cv.details) {
      const camNote = eng.cv.camera_available ? 'Webcam connected.' : 'No webcam detected (demo/mock affect mode).';
      cvHint.textContent = `${eng.cv.details.description} (${camNote})`;
    }
  }
  if (chip && eng.nlp && eng.cv) {
    chip.textContent = `${eng.nlp.active} · CV ${eng.cv.active}`;
  }
}

function themeColors() {
  const cs = getComputedStyle(document.documentElement);
  return {
    indigo: cs.getPropertyValue('--indigo').trim() || '#0B1325',
    border: cs.getPropertyValue('--border').trim() || 'rgba(11, 19, 37, 0.11)',
    muted: cs.getPropertyValue('--indigo-muted').trim() || 'rgba(11, 19, 37, 0.55)',
    celadon: cs.getPropertyValue('--celadon').trim() || '#A9CDBE',
    gold: cs.getPropertyValue('--gold').trim() || '#F2B53A'
  };
}

function renderOverviewCharts() {
  const moodScores = (state.mood && state.mood.history_scores) || [];
  const scans = (state.monitoring && state.monitoring.recent_scans) || [];
  const riskScores = [...scans].reverse().map((s) => s.harm_score);

  const emptyEl = document.getElementById('ov-chart-empty');
  const wrapEl = document.getElementById('ov-chart-wrap');

  if (!moodScores.length && !riskScores.length) {
    emptyEl.classList.remove('hidden');
    wrapEl.classList.add('hidden');
    return;
  }

  emptyEl.classList.add('hidden');
  wrapEl.classList.remove('hidden');

  const colors = themeColors();
  const canvas = document.getElementById('ov-trend-canvas');
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const pad = { l: 34, r: 12, t: 12, b: 20 };
  const gw = w - pad.l - pad.r;
  const gh = h - pad.t - pad.b;

  // Minimal grid
  ctx.strokeStyle = colors.border;
  ctx.lineWidth = 1;
  [0, 0.5, 1].forEach((t) => {
    const y = pad.t + t * gh;
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(w - pad.r, y);
    ctx.stroke();
  });

  if (moodScores.length) {
    drawSeries(ctx, moodScores, -1, 1, pad, gw, gh, colors.celadon, 2.4, colors.gold);
  }
  if (riskScores.length) {
    drawSeries(ctx, riskScores, 0, 1, pad, gw, gh, colors.gold, 2.2, colors.gold);
  }
}

function renderMoodView() {
  const mood = state.mood;
  const mon = state.monitoring;
  if (!mood) return;

  const compound = Number(mood.compound_score || 0);
  document.getElementById('mood-val-compound').textContent = (compound >= 0 ? '+' : '') + compound.toFixed(2);
  document.getElementById('mood-val-trend').textContent = `Trend: ${(mood.trend || 'stable').charAt(0).toUpperCase() + (mood.trend || 'stable').slice(1)}`;
  const cam = state.camera || {};
  const emoName = mood.dominant_emotion || cam.emotion || 'neutral';
  document.getElementById('mood-val-emotion').textContent = cam.smile_detected
    ? `${emoName} (smile)`
    : emoName;
  document.getElementById('mood-val-drop').textContent = `${Math.round((mood.mood_drop_pct || 0) * 100)}%`;
  document.getElementById('mood-val-baseline').textContent =
    mood.baseline !== null && mood.baseline !== undefined
      ? `Baseline: ${mood.baseline >= 0 ? '+' : ''}${Number(mood.baseline).toFixed(2)}`
      : 'Baseline calibrating';
  document.getElementById('mood-val-spiral').textContent = mood.is_spiraling ? 'Stress pattern' : 'Steady';
  document.getElementById('mood-val-samples').textContent = `${mood.window_entries || 0} readings in window`;

  // Mood chart
  const scores = mood.history_scores || [];
  const mEmpty = document.getElementById('mood-chart-empty');
  const mWrap = document.getElementById('mood-chart-wrap');
  if (!scores.length) {
    mEmpty.classList.remove('hidden');
    mWrap.classList.add('hidden');
  } else {
    mEmpty.classList.add('hidden');
    mWrap.classList.remove('hidden');
    const canvas = document.getElementById('mood-history-canvas');
    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    const pad = { l: 34, r: 12, t: 12, b: 22 };
    const gw = canvas.width - pad.l - pad.r;
    const gh = canvas.height - pad.t - pad.b;

    const colors = themeColors();
    ctx.strokeStyle = colors.border;
    ctx.lineWidth = 1;
    [0, 0.5, 1].forEach((t) => {
      const y = pad.t + t * gh;
      ctx.beginPath();
      ctx.moveTo(pad.l, y);
      ctx.lineTo(canvas.width - pad.r, y);
      ctx.stroke();
    });
    ctx.fillStyle = colors.muted;
    ctx.font = '11px "IBM Plex Sans", sans-serif';
    ctx.fillText('+1', 6, pad.t + 8);
    ctx.fillText('0', 10, pad.t + gh / 2 + 4);
    ctx.fillText('-1', 6, canvas.height - pad.b);

    drawSeries(ctx, scores, -1, 1, pad, gw, gh, colors.indigo, 2.2, colors.gold);
  }

  // Pattern frequency bars from real scans
  const scans = (mon && mon.recent_scans) || [];
  const counts = {};
  scans.forEach((s) => {
    (s.flags || []).forEach((f) => {
      const label = f.toLowerCase().includes('toxic')
        ? 'Harmful language'
        : f.toLowerCase().includes('doom')
        ? 'Fear-heavy content'
        : f.toLowerCase().includes('rage')
        ? 'Outrage triggers'
        : f.toLowerCase().includes('misinfo')
        ? 'Unverified claims'
        : f;
      counts[label] = (counts[label] || 0) + 1;
    });
  });

  const pEmpty = document.getElementById('patterns-chart-empty');
  const pBars = document.getElementById('patterns-chart-bars');
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);
  if (!entries.length) {
    pEmpty.classList.remove('hidden');
    pBars.classList.add('hidden');
  } else {
    pEmpty.classList.add('hidden');
    pBars.classList.remove('hidden');
    const maxV = entries[0][1];
    pBars.innerHTML = entries
      .map(([label, cnt]) => {
        const pct = Math.round((cnt / maxV) * 100);
        return `
          <div>
            <div class="bar-item-head"><span>${label}</span><span class="mono">${cnt}</span></div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:#F2B53A;"></div></div>
          </div>
        `;
      })
      .join('');
  }
}

function drawSeries(ctx, vals, min, max, pad, gw, gh, color, width, accentColor = '#F2B53A') {
  const pts = vals.map((v, i) => ({
    x: vals.length === 1 ? pad.l + gw / 2 : pad.l + (i / (vals.length - 1)) * gw,
    y: pad.t + (1 - Math.max(0, Math.min(1, (v - min) / (max - min)))) * gh
  }));

  ctx.beginPath();
  ctx.moveTo(pts[0].x, pts[0].y);
  pts.forEach((p) => ctx.lineTo(p.x, p.y));
  ctx.strokeStyle = color;
  ctx.lineWidth = width;
  ctx.stroke();

  pts.forEach((p, idx) => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, idx === pts.length - 1 ? 4 : 2.5, 0, Math.PI * 2);
    ctx.fillStyle = idx === pts.length - 1 ? accentColor : color;
    ctx.fill();
  });
}

function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

/* ── Actions: Monitoring ─────────────────────────────────────────────────── */

async function handleMonitorAction(endpoint, toastTitle, toastMsg) {
  try {
    const interval = Number(document.getElementById('mon-interval-select')?.value || 8);
    const opts =
      endpoint === '/monitoring/start'
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ interval_sec: interval }) }
        : { method: 'POST' };
    state.monitoring = await apiFetch(endpoint, opts);
    renderMonitoringState();
    renderOverview();
    showToast(toastTitle, toastMsg);
  } catch (err) {
    showToast('Monitoring Error', err.message);
  }
}

async function scanScreenOnce() {
  const btn = document.getElementById('mon-btn-scan-once');
  btn.disabled = true;
  btn.textContent = 'Scanning...';
  try {
    const data = await apiFetch('/screen/analyze', {}, 30000);
    document.getElementById('mon-screen-empty').classList.add('hidden');
    document.getElementById('mon-screen-result').classList.remove('hidden');

    const analysis = data.analysis;
    const riskChip = document.getElementById('mon-latest-risk');
    if (analysis) {
      const harm = Number(analysis.harm_score || 0);
      riskChip.textContent = harm >= 0.45 ? `Elevated (${Math.round(harm * 100)}%)` : `Calm (${Math.round(harm * 100)}%)`;
      riskChip.className = `state-chip ${harm >= 0.45 ? 'elevated' : 'calm'}`;
      document.getElementById('mon-screen-summary').textContent =
        harm >= 0.45
          ? `Stress-heavy or emotionally charged wording detected (${analysis.topic || 'Feed'}).`
          : `Visible screen text looks calm (${analysis.topic || 'General'}).`;
      renderKeywordChips(document.getElementById('mon-screen-keywords'), analysis.keywords || []);
    } else {
      riskChip.textContent = 'No text';
      document.getElementById('mon-screen-summary').textContent = data.message || 'No readable post text detected.';
      renderKeywordChips(document.getElementById('mon-screen-keywords'), []);
    }
    document.getElementById('mon-screen-raw').textContent = data.screen_text || data.message || '';
    await syncAll();
  } catch (err) {
    showToast('Screen Scan Error', err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Scan Screen Once';
  }
}

/* ── Actions: Content Check ──────────────────────────────────────────────── */

async function analyzePost() {
  const input = document.getElementById('content-input');
  const text = (input.value || '').trim();
  if (!text) {
    showToast('Text Needed', 'Please paste a post or select a sample first.');
    return;
  }

  const btn = document.getElementById('btn-analyze-post');
  btn.disabled = true;
  btn.textContent = 'Analyzing...';

  try {
    const data = await apiFetch(
      '/intervene',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text })
      },
      30000
    );

    const c = data.content || {};
    const m = data.mood || {};
    const harm = Number(c.harm_score || 0);

    document.getElementById('content-result-empty').classList.add('hidden');
    document.getElementById('content-result-body').classList.remove('hidden');

    const badge = document.getElementById('content-risk-badge');
    if (harm >= 0.65) {
      badge.textContent = 'Take a Pause';
      badge.className = 'state-chip pause';
      document.getElementById('content-headline').textContent = 'Your feed is getting intense';
    } else if (harm >= 0.35 || (c.flags && c.flags.length)) {
      badge.textContent = 'Elevated';
      badge.className = 'state-chip elevated';
      document.getElementById('content-headline').textContent = 'Emotionally charged patterns detected';
    } else {
      badge.textContent = 'Calm';
      badge.className = 'state-chip calm';
      document.getElementById('content-headline').textContent = 'Low stress pressure';
    }

    const iv = data.intervention;
    document.getElementById('content-meaning').textContent =
      (iv && iv.content_explanation) ||
      (harm >= 0.35
        ? 'This post uses wording that can raise frustration, worry, or urgency.'
        : 'This post appears balanced and unlikely to add stress.');
    const topicMetaEl = document.getElementById('content-topic-meta');
    if (topicMetaEl) {
      topicMetaEl.textContent = `Topic: ${c.topic || 'General'} · NLP: ${c.nlp_version || 'v3_deep'}`;
    }
    renderKeywordChips(document.getElementById('content-keywords'), c.keywords || []);

    const signals = describeContentSignals(c, m);
    const sigWrap = document.getElementById('content-signal-cards');
    sigWrap.innerHTML = signals.length
      ? signals
          .map(
            (s) => `
          <div class="signal-explain-card">
            <h4>${s.title} (${Math.round(s.val * 100)}%)</h4>
            <p><strong>What it means:</strong> ${s.meaning}</p>
            <p><strong>Why it matters:</strong> ${s.why}</p>
            <p><strong>What helps:</strong> ${s.action}</p>
          </div>
        `
          )
          .join('')
      : '<div class="empty-box sm">No elevated stress signals were found in this text.</div>';

    // Update Overview Latest Insight as well
    document.getElementById('ov-insight-empty').classList.add('hidden');
    document.getElementById('ov-insight-body').classList.remove('hidden');
    document.getElementById('ov-latest-risk').textContent = badge.textContent;
    document.getElementById('ov-latest-risk').className = badge.className;
    document.getElementById('ov-insight-lead').textContent = document.getElementById('content-meaning').textContent;
    document.getElementById('ov-insight-bars').innerHTML = signals
      .slice(0, 3)
      .map(
        (s) => `
      <div>
        <div class="bar-item-head"><span>${s.title}</span><span class="mono">${Math.round(s.val * 100)}%</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:${Math.round(s.val * 100)}%;background:${s.val >= 0.45 ? '#F2B53A' : '#A9CDBE'};"></div></div>
      </div>
    `
      )
      .join('');

    const ivBox = document.getElementById('content-iv-box');
    if (data.intervene && iv) {
      ivBox.classList.remove('hidden');
      document.getElementById('content-iv-title').textContent = iv.technique_name || 'A moment to reset';
      document.getElementById('content-iv-why').textContent = iv.headline || iv.why || '';
      document.getElementById('ov-rec-title').textContent = iv.technique_name || 'A moment to reset';
      document.getElementById('ov-rec-body').textContent = iv.headline || iv.why || '';
      document.getElementById('ov-rec-duration').textContent = iv.duration || '3 min';
    } else {
      ivBox.classList.add('hidden');
    }

    document.getElementById('content-raw-scores').innerHTML = `
      <div>Toxicity: <strong>${Math.round((c.toxicity || 0) * 100)}%</strong></div>
      <div>Doom content: <strong>${Math.round((c.doom_score || 0) * 100)}%</strong></div>
      <div>Rage-bait: <strong>${Math.round((c.rage_bait_score || 0) * 100)}%</strong></div>
      <div>Misinfo risk: <strong>${Math.round((c.misinfo_risk || 0) * 100)}%</strong></div>
      <div>Sentiment: <strong>${c.sentiment_label || 'NEUTRAL'} (${Number(c.sentiment_score || 0).toFixed(2)})</strong></div>
      <div>Harm index: <strong>${Math.round(harm * 100)}%</strong></div>
    `;

    await syncAll();
  } catch (err) {
    showToast('Analysis Error', err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Analyze Content';
  }
}

/* ── Actions: Therapy & Breathing ────────────────────────────────────────── */

async function startTherapySession() {
  const btn = document.getElementById('btn-start-therapy');
  btn.disabled = true;
  btn.textContent = 'Preparing...';
  try {
    const data = await apiFetch('/therapy/session', {}, 15000);
    const t = data.therapy || {};
    showCbtPractice(t.technique_name || 'Guided Reset', t.duration || '3–5 min', t.headline, t.steps || [], t.why || '');
  } catch (err) {
    showToast('Therapy Mode Error', err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = 'Get Personalized Reset';
  }
}

function showCbtPractice(title, duration, headline, steps, why) {
  document.getElementById('th-cbt-empty').classList.add('hidden');
  document.getElementById('th-cbt-body').classList.remove('hidden');
  document.getElementById('th-cbt-title').textContent = title;
  document.getElementById('th-cbt-duration').textContent = duration;
  document.getElementById('th-cbt-headline').textContent = headline || '';
  document.getElementById('th-cbt-steps').innerHTML = (steps || [])
    .map((s) => `<li>${escapeHtml(String(s).replace(/^\d+\.\s*/, ''))}</li>`)
    .join('');
  document.getElementById('th-cbt-why').textContent = why ? `Why this helps: ${why}` : '';
}

function toggleBreathing() {
  const orb = document.getElementById('th-breathe-orb');
  const phaseEl = document.getElementById('th-breathe-phase');
  const secsEl = document.getElementById('th-breathe-secs');
  const btn = document.getElementById('btn-th-breathe');

  if (state.breatheRunning) {
    state.breatheRunning = false;
    clearInterval(state.breatheTimer);
    orb.className = 'breathe-orb';
    phaseEl.textContent = 'Ready';
    secsEl.textContent = '4s';
    btn.textContent = 'Start Breathing';
    return;
  }

  state.breatheRunning = true;
  btn.textContent = 'Pause Breathing';
  const phases = [
    { cls: 'inhale', label: 'Inhale', sec: 4 },
    { cls: 'hold', label: 'Hold', sec: 4 },
    { cls: 'exhale', label: 'Exhale', sec: 4 }
  ];
  let idx = 0;
  let rem = phases[0].sec;
  const paint = () => {
    orb.className = `breathe-orb ${phases[idx].cls}`;
    phaseEl.textContent = phases[idx].label;
    secsEl.textContent = `${rem}s`;
  };
  paint();
  state.breatheTimer = setInterval(() => {
    rem--;
    if (rem <= 0) {
      idx = (idx + 1) % phases.length;
      rem = phases[idx].sec;
    }
    paint();
  }, 1000);
}

/* ── Event Bindings ──────────────────────────────────────────────────────── */

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.nav-btn').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });
  document.querySelectorAll('[data-jump]').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.jump));
  });

  // Overview monitoring controls
  document.getElementById('ov-btn-start').addEventListener('click', () =>
    handleMonitorAction('/monitoring/start', 'Monitoring Active', 'Background screen monitoring has started.')
  );
  document.getElementById('ov-btn-pause').addEventListener('click', () =>
    handleMonitorAction('/monitoring/pause', 'Monitoring Paused', 'Screen scanning is paused.')
  );
  document.getElementById('ov-btn-resume').addEventListener('click', () =>
    handleMonitorAction('/monitoring/resume', 'Monitoring Active', 'Background monitoring resumed.')
  );
  document.getElementById('ov-btn-stop').addEventListener('click', () =>
    handleMonitorAction('/monitoring/stop', 'Monitoring Stopped', 'Screen scanning and monitoring alerts stopped immediately.')
  );
  document.getElementById('ov-btn-therapy').addEventListener('click', () => switchView('therapy'));

  // Live Monitoring page controls
  document.getElementById('mon-btn-start').addEventListener('click', () =>
    handleMonitorAction('/monitoring/start', 'Monitoring Active', 'Background screen monitoring is now active.')
  );
  document.getElementById('mon-btn-pause').addEventListener('click', () =>
    handleMonitorAction('/monitoring/pause', 'Monitoring Paused', 'Background monitoring paused.')
  );
  document.getElementById('mon-btn-stop').addEventListener('click', () =>
    handleMonitorAction('/monitoring/stop', 'Monitoring Stopped', 'All scanning and alerts stopped immediately.')
  );
  document.getElementById('mon-btn-scan-once').addEventListener('click', scanScreenOnce);
  document.getElementById('mon-interval-select').addEventListener('change', async (e) => {
    try {
      await apiFetch('/monitoring/interval', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ interval_sec: Number(e.target.value) })
      });
      showToast('Interval Updated', `Check frequency set to every ${e.target.value}s.`);
    } catch (err) {
      showToast('Update Failed', err.message);
    }
  });

  // Content Check controls
  const cInput = document.getElementById('content-input');
  cInput.addEventListener('input', () => {
    const n = cInput.value.length;
    document.getElementById('content-char-count').textContent = `${n} character${n === 1 ? '' : 's'}`;
  });
  document.getElementById('content-preset').addEventListener('change', (e) => {
    if (!e.target.value) return;
    cInput.value = PRESETS[e.target.value] || '';
    document.getElementById('content-char-count').textContent = `${cInput.value.length} characters`;
  });
  document.getElementById('btn-clear-content').addEventListener('click', () => {
    cInput.value = '';
    document.getElementById('content-preset').value = '';
    document.getElementById('content-char-count').textContent = '0 characters';
  });
  document.getElementById('btn-analyze-post').addEventListener('click', analyzePost);
  document.getElementById('btn-content-go-therapy').addEventListener('click', () => switchView('therapy'));

  // Mood Insights controls
  document.getElementById('btn-reset-baseline').addEventListener('click', async () => {
    try {
      await apiFetch('/mood/reset-baseline', { method: 'POST' });
      showToast('Baseline Reset', 'Your mood baseline has been cleared for fresh calibration.');
      await syncAll();
    } catch (err) {
      showToast('Reset Failed', err.message);
    }
  });
  document.getElementById('btn-generate-weekly').addEventListener('click', async () => {
    try {
      const data = await apiFetch('/mood/weekly', {}, 15000);
      document.getElementById('weekly-empty').classList.add('hidden');
      document.getElementById('weekly-body').classList.remove('hidden');
      document.getElementById('wk-avg').textContent = data.average_mood !== undefined ? Number(data.average_mood).toFixed(2) : '—';
      document.getElementById('wk-best').textContent = data.best_reading !== undefined ? Number(data.best_reading).toFixed(2) : '—';
      document.getElementById('wk-worst').textContent = data.worst_reading !== undefined ? Number(data.worst_reading).toFixed(2) : '—';
      document.getElementById('wk-summary').textContent = data.gemini_summary || 'Not enough readings yet for a summary.';
    } catch (err) {
      showToast('Summary Error', err.message);
    }
  });

  // Therapy Mode controls
  document.getElementById('btn-start-therapy').addEventListener('click', startTherapySession);
  document.getElementById('btn-th-breathe').addEventListener('click', toggleBreathing);
  document.getElementById('btn-send-reminder').addEventListener('click', async () => {
    try {
      const data = await apiFetch('/therapy/reminder');
      showToast(data.title || 'Break Reminder', data.body || 'Take a 2-minute screen break.');
    } catch (err) {
      showToast('Reminder Error', err.message);
    }
  });
  document.querySelectorAll('.practice-card').forEach((card) => {
    card.addEventListener('click', () => {
      const guide = PRACTICE_GUIDES[card.dataset.practice];
      if (guide) {
        showCbtPractice(guide.title, '2–4 min', 'Self-guided practice', guide.steps, guide.why);
      }
    });
  });

  // Global test notification
  document.getElementById('btn-test-toast').addEventListener('click', async () => {
    try {
      const data = await apiFetch('/notify/test');
      showToast('Desktop Alert Triggered', data.sent ? 'Windows notification sent.' : data.message || 'Notification attempted.');
    } catch (err) {
      showToast('Notification Error', err.message);
    }
  });

  // Handle ?action=break from Windows toast action button
  const params = new URLSearchParams(window.location.search);
  if (params.get('action') === 'break') {
    switchView('therapy');
    toggleBreathing();
  }

  // Theme selector
  const savedTheme = localStorage.getItem('clarityTheme') || 'cream';
  applyTheme(savedTheme);
  document.getElementById('theme-select').addEventListener('change', (e) => {
    applyTheme(e.target.value);
    showToast('Theme Updated', `Switched to ${e.target.options[e.target.selectedIndex].text}.`);
  });

  // NLP & CV version selectors
  document.getElementById('nlp-version-select').addEventListener('change', async (e) => {
    try {
      const nlpInfo = await apiFetch('/engines/nlp', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version: e.target.value })
      });
      if (!state.engines) state.engines = {};
      state.engines.nlp = nlpInfo;
      renderEngineSelectors();
      showToast('NLP Version Updated', nlpInfo.details ? nlpInfo.details.name : e.target.value);
    } catch (err) {
      showToast('NLP Switch Error', err.message);
    }
  });

  document.getElementById('cv-version-select').addEventListener('change', async (e) => {
    try {
      const cvInfo = await apiFetch('/engines/cv', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version: e.target.value })
      });
      if (!state.engines) state.engines = {};
      state.engines.cv = cvInfo;
      renderEngineSelectors();
      showToast('CV Backend Updated', cvInfo.details ? cvInfo.details.name : e.target.value);
    } catch (err) {
      showToast('CV Switch Error', err.message);
    }
  });

  // Daily Screen Time & Social Media Break Timer
  document.getElementById('bt-btn-start').addEventListener('click', async () => {
    const user_name = (document.getElementById('bt-name').value || 'Ashar').trim();
    const limit_minutes = Math.max(0.05, Number(document.getElementById('bt-minutes').value || 30));
    const goal_label = (document.getElementById('bt-goal').value || 'Social Media').trim();
    try {
      state.breakTimer = await apiFetch('/break-timer/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_name, limit_minutes, goal_label })
      });
      renderBreakTimer();
      showToast('Screen Timer Started', `${user_name}, reminder set for ${limit_minutes} min on ${goal_label}.`);
    } catch (err) {
      showToast('Timer Error', err.message);
    }
  });

  document.getElementById('bt-btn-pause').addEventListener('click', async () => {
    try {
      state.breakTimer = await apiFetch('/break-timer/pause', { method: 'POST' });
      renderBreakTimer();
    } catch (err) {
      showToast('Timer Error', err.message);
    }
  });

  document.getElementById('bt-btn-reset').addEventListener('click', async () => {
    try {
      state.breakTimer = await apiFetch('/break-timer/reset', { method: 'POST' });
      renderBreakTimer();
      showToast('Timer Reset', 'Daily screen time counter reset to 00:00.');
    } catch (err) {
      showToast('Timer Error', err.message);
    }
  });

  // Break Modal actions
  document.getElementById('bm-btn-therapy').addEventListener('click', async () => {
    try {
      state.breakTimer = await apiFetch('/break-timer/acknowledge', { method: 'POST' });
    } catch (_) {}
    document.getElementById('break-modal-backdrop').classList.add('hidden');
    switchView('therapy');
    if (!state.breatheRunning) toggleBreathing();
  });

  document.getElementById('bm-btn-snooze').addEventListener('click', async () => {
    try {
      state.breakTimer = await apiFetch('/break-timer/snooze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ extra_minutes: 5 })
      });
      renderBreakTimer();
      showToast('Snoozed 5 Minutes', 'We will remind you again in 5 minutes.');
    } catch (err) {
      showToast('Snooze Error', err.message);
    }
  });

  document.getElementById('bm-btn-dismiss').addEventListener('click', async () => {
    try {
      state.breakTimer = await apiFetch('/break-timer/acknowledge', { method: 'POST' });
    } catch (_) {}
    document.getElementById('break-modal-backdrop').classList.add('hidden');
  });

  // Smooth 1s client countdown tick synced with backend
  state.breakTickTimer = setInterval(async () => {
    if (!state.breakTimer || !state.breakTimer.active) return;
    state.breakTimer.elapsed_sec = (state.breakTimer.elapsed_sec || 0) + 1;
    state.breakTimer.remaining_sec = Math.max(0, (state.breakTimer.limit_sec || 0) - state.breakTimer.elapsed_sec);
    const lim = Math.max(1, state.breakTimer.limit_sec || 1);
    state.breakTimer.progress_pct = Math.min(100, (state.breakTimer.elapsed_sec / lim) * 100);
    if (state.breakTimer.remaining_sec <= 0 && !state.breakTimer.triggered) {
      try {
        state.breakTimer = await apiFetch('/break-timer/status', {}, 4000);
      } catch (_) {
        state.breakTimer.triggered = true;
        state.breakTimer.acknowledged = false;
      }
    }
    renderBreakTimer();
  }, 1000);

  syncAll();
  state.pollTimer = setInterval(syncAll, 2500);
});
