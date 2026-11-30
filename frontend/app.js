/**
 * Regain Clarity — Production-Grade Minimalist Frontend Application
 * Designed with Apple Pro & Linear Aesthetic Standards
 * Connects directly to FastAPI backend on http://localhost:8000/api
 */

const API_BASE = 'http://localhost:8000/api';

// Application State
const state = {
  theme: localStorage.getItem('clarity_theme') || 'dark',
  font: localStorage.getItem('clarity_font') || 'jakarta',
  moodHistory: [],
  autoMoodInterval: null,
  moodPollRateSec: 5,
  autoScreenInterval: null,
  screenPollRateSec: 8,
  therapyReminderInterval: null,
  therapyReminderMins: 45,
  lastTherapyReminderTs: Date.now(),
  pacerTimer: null,
  pacerState: 'idle', // 'inhale', 'hold', 'exhale'
  pacerCountdown: 4,
};

// Preset Benchmark Scenarios
const BENCHMARK_PRESETS = {
  normal: "Enjoying a quiet espresso this morning. Grateful for the calm moments before work begins. Hope everyone has a productive day ahead.",
  doom: "Climate scientists confirm the final irreversible tipping point has been breached. Food systems will collapse within our lifetime and nothing is being done. Chaos and extinction are guaranteed.",
  rage: "BREAKING: Secret government documents EXPOSED hiding the truth! Share this immediately before it gets DELETED! They are lying to us and destroying our freedom!",
  misinfo: "Doctors and scientists don't want you to know: this natural wild root completely cures cancer in 48 hours. Secret pharma documents officially confirm this.",
  spiral: "Everything is falling apart and nobody cares. Every single day the world gets darker, jobs are gone, and there is literally no future for our generation.",
  custom: ""
};

// ==========================================================================
// INITIALIZATION
// ==========================================================================
document.addEventListener('DOMContentLoaded', () => {
  // Apply persisted theme & typography
  applyTheme(state.theme);
  applyTypography(state.font);

  // Initialize Lucide icons
  if (window.lucide) {
    lucide.createIcons();
  }

  // Setup Canvas high DPI
  setupSparklineCanvas();

  // Character counter for textarea
  const feedInput = document.getElementById('feed-content-input');
  if (feedInput) {
    feedInput.addEventListener('input', () => {
      const len = feedInput.value.length;
      document.getElementById('char-counter').textContent = `${len} character${len === 1 ? '' : 's'}`;
    });
  }

  // Initial Health Check & Telemetry Fetch
  checkBackendHealth();
  fetchLiveMood();

  // Start polling
  startAutoMood(state.moodPollRateSec);
  startTherapyCountdown();

  // Window resize handler for canvas redrawing
  window.addEventListener('resize', () => {
    setupSparklineCanvas();
    drawDriftSparkline(state.moodHistory);
  });
});

// ==========================================================================
// THEME & TYPOGRAPHY SYSTEM
// ==========================================================================
function toggleTheme() {
  const newTheme = state.theme === 'dark' ? 'light' : 'dark';
  applyTheme(newTheme);
}

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute('data-theme', theme);
  localStorage.setItem('clarity_theme', theme);

  const themeIcon = document.getElementById('theme-icon');
  if (themeIcon) {
    themeIcon.setAttribute('data-lucide', theme === 'dark' ? 'sun' : 'moon');
    if (window.lucide) lucide.createIcons();
  }

  // Redraw canvas with new theme colors
  drawDriftSparkline(state.moodHistory);
}

function changeTypography(fontName) {
  applyTypography(fontName);
}

function applyTypography(fontName) {
  state.font = fontName;
  document.body.setAttribute('data-font', fontName);
  localStorage.setItem('clarity_font', fontName);

  const select = document.getElementById('typography-select');
  if (select && select.value !== fontName) {
    select.value = fontName;
  }
}

// Navigation Tab Switcher
function switchNavTab(tabId) {
  document.querySelectorAll('.nav-tab-btn').forEach(btn => {
    btn.classList.toggle('active', btn.getAttribute('data-tab') === tabId);
  });

  const targetSection = document.getElementById(`section-${tabId}`);
  if (targetSection) {
    targetSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

// ==========================================================================
// API TELEMETRY & HEALTH
// ==========================================================================
async function checkBackendHealth() {
  const dot = document.getElementById('api-status-dot');
  const label = document.getElementById('api-status-label');

  try {
    const res = await fetch(`${API_BASE}/health`, { signal: AbortSignal.timeout(3500) });
    if (res.ok) {
      dot.className = 'status-dot pulsing';
      label.textContent = 'Engine Ready';
    } else {
      throw new Error('Non-200 status');
    }
  } catch (err) {
    dot.className = 'status-dot offline';
    label.textContent = 'Engine Offline';
  }
}

// ==========================================================================
// MOOD & EMOTION ENGINE
// ==========================================================================
async function fetchLiveMood() {
  try {
    const res = await fetch(`${API_BASE}/mood/state`, { signal: AbortSignal.timeout(6000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    const mood = data.mood || {};
    const cam = data.camera || {};

    const compound = mood.compound_score !== undefined ? mood.compound_score : 0;
    const dominantEmotion = mood.dominant_emotion || cam.emotion || 'neutral';
    const trend = mood.trend || 'stable';
    const dropPct = mood.mood_drop_pct || 0;
    const isSpiraling = mood.is_spiraling || false;
    const baseline = mood.baseline !== null && mood.baseline !== undefined ? mood.baseline : null;
    const scores = mood.history_scores || [];
    const windowEntries = mood.window_entries || 0;

    // Update HUD 1: Compound Mood
    const hudMoodVal = document.getElementById('hud-mood-val');
    hudMoodVal.textContent = (compound >= 0 ? '+' : '') + compound.toFixed(2);
    hudMoodVal.style.color = compound > 0.2 ? 'var(--status-emerald)' : compound < -0.2 ? 'var(--status-rose)' : 'var(--text-primary)';

    const hudTrend = document.getElementById('hud-mood-trend');
    hudTrend.textContent = trend.toUpperCase();
    hudTrend.className = `metric-pill ${trend === 'improving' ? 'pill-emerald' : trend === 'declining' ? 'pill-rose' : 'pill-neutral'}`;

    document.getElementById('hud-window-samples').textContent = `${windowEntries} sample${windowEntries === 1 ? '' : 's'}`;

    // Update HUD 2: Camera Emotion
    const hudCamEmotion = document.getElementById('hud-cam-emotion');
    hudCamEmotion.textContent = dominantEmotion;
    const camScore = cam.mood_score !== undefined ? cam.mood_score : 0;
    document.getElementById('hud-cam-score').textContent = (camScore >= 0 ? '+' : '') + camScore.toFixed(2);

    // Update HUD 4: Spiral Guard & Baseline
    const hudDropVal = document.getElementById('hud-drop-val');
    hudDropVal.textContent = `${(dropPct * 100).toFixed(0)}%`;
    document.getElementById('hud-baseline-val').textContent = baseline !== null ? ((baseline >= 0 ? '+' : '') + baseline.toFixed(2)) : 'Calc...';

    const hudSpiralBadge = document.getElementById('hud-spiral-badge');
    if (isSpiraling) {
      hudSpiralBadge.className = 'metric-pill pill-rose';
      hudSpiralBadge.textContent = 'SPIRAL DETECTED';
      showToast('⚠️ Mental Health Spiral Detected', 'Continuous negative drift detected. We recommend initiating a Therapy reset session.');
    } else if (dropPct > 0.3) {
      hudSpiralBadge.className = 'metric-pill pill-amber';
      hudSpiralBadge.textContent = 'ANXIETY SPIKE';
    } else {
      hudSpiralBadge.className = 'metric-pill pill-emerald';
      hudSpiralBadge.textContent = 'GUARDED';
    }

    // Update Radial Emotion Ring
    updateRadialEmotionRing(compound, dominantEmotion);

    // Update Right Panel Statistics
    document.getElementById('stat-dominant-emotion').textContent = dominantEmotion.charAt(0).toUpperCase() + dominantEmotion.slice(1);
    document.getElementById('stat-mood-trend').textContent = trend.charAt(0).toUpperCase() + trend.slice(1);
    document.getElementById('stat-anxiety-drop').textContent = `${(dropPct * 100).toFixed(0)}%`;
    const statSpiralState = document.getElementById('stat-spiral-state');
    statSpiralState.textContent = isSpiraling ? 'Alert' : 'Normal';
    statSpiralState.style.color = isSpiraling ? 'var(--status-rose)' : 'var(--status-emerald)';

    // Update Sparkline Chart
    if (scores.length > 0) {
      state.moodHistory = scores;
    } else if (state.moodHistory.length === 0) {
      state.moodHistory = [compound];
    } else {
      state.moodHistory.push(compound);
      if (state.moodHistory.length > 30) state.moodHistory.shift();
    }
    drawDriftSparkline(state.moodHistory);

    // Check health dot
    const dot = document.getElementById('api-status-dot');
    dot.className = 'status-dot pulsing';
    document.getElementById('api-status-label').textContent = 'Engine Active';

  } catch (err) {
    console.warn('Mood poll failed:', err);
    checkBackendHealth();
  }
}

function updateRadialEmotionRing(score, emotion) {
  const ring = document.getElementById('emotion-ring-circle');
  const valText = document.getElementById('radial-emotion-score');
  const labelText = document.getElementById('radial-emotion-label');

  if (!ring) return;

  valText.textContent = (score >= 0 ? '+' : '') + score.toFixed(2);
  labelText.textContent = emotion.toUpperCase();

  // Circle radius 54 => Circumference = 339.292
  const circumference = 339.292;
  // Map score (-1 to +1) to percentage (0 to 1)
  const normalized = Math.max(0, Math.min(1, (score + 1) / 2));
  const offset = circumference - (normalized * circumference);

  ring.style.strokeDashoffset = offset;

  if (score > 0.2) {
    ring.setAttribute('stroke', 'var(--status-emerald)');
    valText.style.color = 'var(--status-emerald)';
  } else if (score < -0.2) {
    ring.setAttribute('stroke', 'var(--status-rose)');
    valText.style.color = 'var(--status-rose)';
  } else {
    ring.setAttribute('stroke', 'var(--status-amber)');
    valText.style.color = 'var(--status-amber)';
  }
}

// Reset Baseline
async function resetBaseline() {
  try {
    await fetch(`${API_BASE}/mood/reset-baseline`, {
      method: 'POST',
      signal: AbortSignal.timeout(4000)
    });
    showToast('Baseline Calibrated', 'Mood tracker baseline has been recalibrated to current baseline.');
    fetchLiveMood();
  } catch (err) {
    showToast('Error', 'Could not reset baseline: ' + err.message);
  }
}

// Auto Mood Interval
function startAutoMood(rateSec) {
  if (state.autoMoodInterval) clearInterval(state.autoMoodInterval);
  state.autoMoodInterval = setInterval(fetchLiveMood, rateSec * 1000);
}

function toggleAutoMood(enabled) {
  if (enabled) {
    startAutoMood(state.moodPollRateSec);
  } else if (state.autoMoodInterval) {
    clearInterval(state.autoMoodInterval);
    state.autoMoodInterval = null;
  }
}

function changeMoodInterval(val) {
  state.moodPollRateSec = parseInt(val, 10);
  if (document.getElementById('auto-mood-toggle')?.checked) {
    startAutoMood(state.moodPollRateSec);
  }
}

// ==========================================================================
// CUSTOM CANVAS SPARKLINE (HIGH DPI, ZERO BLOAT)
// ==========================================================================
function setupSparklineCanvas() {
  const canvas = document.getElementById('drift-sparkline-canvas');
  if (!canvas) return;

  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;

  canvas.width = rect.width * dpr;
  canvas.height = rect.height * dpr;

  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
}

function drawDriftSparkline(scores) {
  const canvas = document.getElementById('drift-sparkline-canvas');
  if (!canvas) return;

  const ctx = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.width / dpr;
  const height = canvas.height / dpr;

  ctx.clearRect(0, 0, width, height);

  if (!scores || scores.length === 0) {
    scores = [0];
  }

  const paddingY = 24;
  const graphH = height - (paddingY * 2);

  // Map scores from [-1, 1] to canvas Y
  const getY = (val) => {
    const clamped = Math.max(-1, Math.min(1, val));
    return paddingY + ((1 - clamped) / 2) * graphH;
  };

  const getX = (idx, total) => {
    if (total <= 1) return width / 2;
    return (idx / (total - 1)) * width;
  };

  // Determine line accent color based on latest score
  const latest = scores[scores.length - 1];
  const strokeColor = latest > 0.2 ? '#10B981' : latest < -0.2 ? '#F43F5E' : '#F59E0B';
  const fillColor = latest > 0.2 ? 'rgba(16, 185, 129, 0.08)' : latest < -0.2 ? 'rgba(244, 63, 94, 0.08)' : 'rgba(245, 158, 11, 0.08)';

  // Build smooth cubic path
  const points = scores.map((val, i) => ({ x: getX(i, scores.length), y: getY(val) }));

  // Draw gradient fill
  if (points.length > 1) {
    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);

    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[i];
      const p1 = points[i + 1];
      const cpX = (p0.x + p1.x) / 2;
      ctx.bezierCurveTo(cpX, p0.y, cpX, p1.y, p1.x, p1.y);
    }

    ctx.lineTo(points[points.length - 1].x, height);
    ctx.lineTo(points[0].x, height);
    ctx.closePath();

    const fillGrad = ctx.createLinearGradient(0, 0, 0, height);
    fillGrad.addColorStop(0, fillColor);
    fillGrad.addColorStop(1, 'transparent');
    ctx.fillStyle = fillGrad;
    ctx.fill();
  }

  // Draw smooth stroke line
  ctx.beginPath();
  ctx.moveTo(points[0].x, points[0].y);

  if (points.length > 1) {
    for (let i = 0; i < points.length - 1; i++) {
      const p0 = points[i];
      const p1 = points[i + 1];
      const cpX = (p0.x + p1.x) / 2;
      ctx.bezierCurveTo(cpX, p0.y, cpX, p1.y, p1.x, p1.y);
    }
  }

  ctx.strokeStyle = strokeColor;
  ctx.lineWidth = 2.2;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.stroke();

  // Draw active pulse head on latest point
  const lastPoint = points[points.length - 1];
  ctx.beginPath();
  ctx.arc(lastPoint.x, lastPoint.y, 4, 0, Math.PI * 2);
  ctx.fillStyle = strokeColor;
  ctx.fill();
  ctx.strokeStyle = state.theme === 'dark' ? '#0B0D10' : '#FFFFFF';
  ctx.lineWidth = 1.5;
  ctx.stroke();
}

// Canvas Hover Tooltip Interaction
const driftBox = document.getElementById('drift-chart-box');
if (driftBox) {
  driftBox.addEventListener('mousemove', (e) => {
    const scores = state.moodHistory;
    if (!scores || scores.length < 2) return;

    const rect = driftBox.getBoundingClientRect();
    const mouseX = e.clientX - rect.left;
    const ratio = Math.max(0, Math.min(1, mouseX / rect.width));
    const idx = Math.round(ratio * (scores.length - 1));
    const scoreVal = scores[idx];

    const tooltip = document.getElementById('chart-tooltip');
    if (tooltip && scoreVal !== undefined) {
      tooltip.style.opacity = '1';
      tooltip.style.left = `${mouseX}px`;
      tooltip.style.top = `35px`;
      tooltip.textContent = `Reading [${idx + 1}]: ${(scoreVal >= 0 ? '+' : '')}${scoreVal.toFixed(2)}`;
    }
  });

  driftBox.addEventListener('mouseleave', () => {
    const tooltip = document.getElementById('chart-tooltip');
    if (tooltip) tooltip.style.opacity = '0';
  });
}

// ==========================================================================
// REELS & SOCIAL FEED ANALYZER
// ==========================================================================
function handlePresetChange(key) {
  if (!key) return;
  const input = document.getElementById('feed-content-input');
  if (input) {
    input.value = BENCHMARK_PRESETS[key] || '';
    const len = input.value.length;
    document.getElementById('char-counter').textContent = `${len} character${len === 1 ? '' : 's'}`;
  }
}

function clearFeedInput() {
  const input = document.getElementById('feed-content-input');
  if (input) {
    input.value = '';
    document.getElementById('char-counter').textContent = '0 characters';
    document.getElementById('feed-preset-select').value = '';
  }
}

async function analyzeFeedContent() {
  const input = document.getElementById('feed-content-input');
  const text = input ? input.value.trim() : '';

  if (!text) {
    showToast('Input Required', 'Please paste a Reel caption or select a benchmark preset first.');
    return;
  }

  const btn = document.getElementById('btn-analyze-content');
  const originalHtml = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span style="display:inline-block;animation:spin 1s linear infinite;">⏳</span> Processing NLP Pipeline...`;

  try {
    const res = await fetch(`${API_BASE}/intervene`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text }),
      signal: AbortSignal.timeout(18000)
    });

    if (!res.ok) throw new Error(`Server returned ${res.status}`);
    const data = await res.json();

    const content = data.content || {};
    const harm = content.harm_score || 0;
    const flags = content.flags || [];
    const intervene = data.intervene || false;
    const intervention = data.intervention || null;

    // Show output area
    const outputArea = document.getElementById('feed-analysis-output');
    outputArea.classList.remove('hidden');

    // Update HUD 3: Feed Harm Pressure
    document.getElementById('hud-harm-val').textContent = `${(harm * 100).toFixed(0)}%`;
    const hudHarmBadge = document.getElementById('hud-harm-badge');
    if (harm < 0.35) {
      hudHarmBadge.className = 'metric-pill pill-emerald';
      hudHarmBadge.textContent = 'SAFE LEVEL';
      document.getElementById('hud-active-flags').textContent = 'Content poses minimal psychological friction';
    } else if (harm < 0.65) {
      hudHarmBadge.className = 'metric-pill pill-amber';
      hudHarmBadge.textContent = 'MODERATE RISK';
      document.getElementById('hud-active-flags').textContent = flags.join(' · ') || 'Elevated arousal pattern detected';
    } else {
      hudHarmBadge.className = 'metric-pill pill-rose';
      hudHarmBadge.textContent = 'HIGH MANIPULATION';
      document.getElementById('hud-active-flags').textContent = flags.join(' · ') || 'Active doomscrolling stimulus';
    }

    // Update Harm Index Display
    document.getElementById('output-harm-index').textContent = `${(harm * 100).toFixed(0)}%`;
    const harmStatus = document.getElementById('output-harm-status');
    if (harm < 0.35) {
      harmStatus.className = 'metric-pill pill-emerald';
      harmStatus.textContent = 'SAFE POST';
    } else if (harm < 0.65) {
      harmStatus.className = 'metric-pill pill-amber';
      harmStatus.textContent = 'MODERATE RISK';
    } else {
      harmStatus.className = 'metric-pill pill-rose';
      harmStatus.textContent = 'HARMFUL REEL';
    }

    // Render Flag Chips
    const flagsRow = document.getElementById('output-flags-row');
    flagsRow.innerHTML = '';
    if (flags.length > 0) {
      flags.forEach(f => {
        const chip = document.createElement('span');
        chip.className = 'metric-pill pill-rose';
        chip.textContent = f;
        flagsRow.appendChild(chip);
      });
    } else {
      const chip = document.createElement('span');
      chip.className = 'metric-pill pill-emerald';
      chip.textContent = '✓ No manipulative triggers identified';
      flagsRow.appendChild(chip);
    }

    // Update 4 Precision Breakdown Bars
    updateSignalBar('toxicity', content.toxicity || 0);
    updateSignalBar('doom', content.doom_score || 0);
    updateSignalBar('rage', content.rage_bait_score || 0);
    updateSignalBar('misinfo', content.misinfo_risk || 0);

    // Update Sentiment Polarity
    const sentLabel = content.sentiment_label || 'NEUTRAL';
    const sentScore = content.sentiment_score !== undefined ? content.sentiment_score : 0;
    const sentEl = document.getElementById('output-sentiment-val');
    sentEl.textContent = `${sentLabel.toUpperCase()} (${(sentScore >= 0 ? '+' : '')}${sentScore.toFixed(2)})`;
    sentEl.style.color = sentScore > 0.1 ? 'var(--status-emerald)' : sentScore < -0.1 ? 'var(--status-rose)' : 'var(--text-secondary)';

    // Update Gemini AI Explanation
    const explanationBox = document.getElementById('gemini-explanation-box');
    const explanationText = document.getElementById('gemini-explanation-text');
    if (intervention && intervention.content_explanation) {
      explanationText.textContent = intervention.content_explanation;
      explanationBox.classList.remove('hidden');
    } else if (harm > 0.45) {
      explanationText.textContent = `Algorithmic analysis detected high viral manipulation indicators. Consuming high-arousal content triggers elevated cortisol and dopamine dysregulation.`;
      explanationBox.classList.remove('hidden');
    } else {
      explanationBox.classList.add('hidden');
    }

    // Render Intervention Protocol Card if triggered
    const ivContainer = document.getElementById('intervention-container');
    if (intervene && intervention) {
      renderInterventionProtocolCard(ivContainer, intervention);
      ivContainer.classList.remove('hidden');
      showToast('🧘 Intervention Triggered', intervention.headline || 'A brief mental reset is recommended.');
    } else {
      ivContainer.classList.add('hidden');
    }

    // Refresh mood after ingestion
    setTimeout(fetchLiveMood, 800);

  } catch (err) {
    showToast('Analysis Error', err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = originalHtml;
  }
}

function updateSignalBar(id, val) {
  const pct = Math.max(0, Math.min(100, Math.round(val * 100)));
  const fill = document.getElementById(`fill-bar-${id}`);
  const valText = document.getElementById(`val-bar-${id}`);

  if (fill && valText) {
    fill.style.width = `${pct}%`;
    valText.textContent = `${pct}%`;

    if (val < 0.35) {
      fill.style.background = 'var(--status-emerald)';
    } else if (val < 0.65) {
      fill.style.background = 'var(--status-amber)';
    } else {
      fill.style.background = 'var(--status-rose)';
    }
  }
}

function renderInterventionProtocolCard(container, iv) {
  const severity = iv.severity || 'MEDIUM';
  const severityClass = severity === 'HIGH' ? 'urgent' : severity === 'LOW' ? 'safe' : '';

  const stepsHtml = (iv.steps || []).map((step, idx) => `
    <div class="protocol-step-item">
      <div class="step-num-bullet">${idx + 1}</div>
      <div>${step}</div>
    </div>
  `).join('');

  container.innerHTML = `
    <div class="intervention-protocol-box ${severityClass}">
      <div class="protocol-badge-row">
        <span class="metric-pill pill-amber">INTERVENTION PROTOCOL TRIGGERED</span>
        <span class="text-mono text-tertiary" style="font-size:0.75rem;">EST: ${iv.duration || '5 min'}</span>
      </div>
      <div class="protocol-headline">${iv.headline || 'Take a few minutes to reset your cognitive state.'}</div>
      <div class="protocol-technique-tag">
        <i data-lucide="compass" style="width:14px;height:14px;"></i>
        <span>${iv.technique_name || 'Breathing & Sensory Grounding'}</span>
      </div>
      <div class="protocol-step-list">
        ${stepsHtml}
      </div>
      ${iv.why ? `<div class="protocol-clinical-why"><i data-lucide="info" style="width:13px;height:13px;"></i> ${iv.why}</div>` : ''}
    </div>
  `;

  if (window.lucide) lucide.createIcons();
}

// ==========================================================================
// REAL-TIME SCREEN OCR & MONITOR
// ==========================================================================
async function analyzeScreenOnce() {
  const textSnippet = document.getElementById('screen-text-snippet');
  const tsLabel = document.getElementById('screen-capture-ts');
  const correlationRow = document.getElementById('screen-correlation-row');

  textSnippet.textContent = 'Capturing primary monitor and running OCR extraction...';
  tsLabel.textContent = 'Processing frame...';

  try {
    const res = await fetch(`${API_BASE}/screen/analyze`, { signal: AbortSignal.timeout(24000) });
    if (!res.ok) throw new Error(`Screen monitor endpoint returned ${res.status}`);
    const data = await res.json();

    const screenText = (data.screen_text || data.message || 'No readable text').trim();
    const analysis = data.analysis;
    const reaction = data.reaction || {};

    tsLabel.textContent = `Captured at ${new Date().toLocaleTimeString()}`;
    textSnippet.textContent = screenText.length > 500 ? screenText.slice(0, 500) + '...' : screenText;

    if (analysis) {
      correlationRow.classList.remove('hidden');
      const harm = analysis.harm_score || 0;
      const camEmotion = reaction.camera_emotion || 'neutral';

      document.getElementById('screen-paired-emotion').textContent = camEmotion.charAt(0).toUpperCase() + camEmotion.slice(1);
      const pairedHarm = document.getElementById('screen-paired-harm');
      pairedHarm.textContent = `${(harm * 100).toFixed(0)}%`;
      pairedHarm.style.color = harm > 0.45 ? 'var(--status-rose)' : 'var(--status-emerald)';

      if (harm >= 0.45 || (analysis.flags && analysis.flags.length > 0)) {
        showToast('Screen Risk Alert', `Potentially harmful screen content detected (${(harm * 100).toFixed(0)}% harm index).`);
      }
    } else {
      correlationRow.classList.add('hidden');
    }

    fetchLiveMood();

  } catch (err) {
    textSnippet.textContent = `OCR Capture Error: ${err.message}`;
    tsLabel.textContent = 'Failed';
  }
}

function updateScreenRateLabel(val) {
  document.getElementById('screen-rate-label').textContent = `${val}s`;
  state.screenPollRateSec = parseInt(val, 10);
  if (document.getElementById('auto-screen-check')?.checked) {
    startAutoScreen(state.screenPollRateSec);
  }
}

function startAutoScreen(rateSec) {
  if (state.autoScreenInterval) clearInterval(state.autoScreenInterval);
  state.autoScreenInterval = setInterval(analyzeScreenOnce, rateSec * 1000);
}

function toggleAutoScreen(enabled) {
  if (enabled) {
    startAutoScreen(state.screenPollRateSec);
    analyzeScreenOnce();
    showToast('Screen Monitor Active', `Screen OCR will sample every ${state.screenPollRateSec}s.`);
  } else if (state.autoScreenInterval) {
    clearInterval(state.autoScreenInterval);
    state.autoScreenInterval = null;
    showToast('Screen Monitor Paused', 'Continuous screen extraction paused.');
  }
}

// ==========================================================================
// ON-DEMAND THERAPY & BREATHING PACER
// ==========================================================================
async function initiateTherapySession() {
  const btn = document.getElementById('btn-start-therapy');
  const originalText = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = `<span>Retrieving from ChromaDB...</span>`;

  try {
    const res = await fetch(`${API_BASE}/therapy/session`, { signal: AbortSignal.timeout(12000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    const therapy = data.therapy || {};
    const cardOutput = document.getElementById('therapy-card-output');
    cardOutput.classList.remove('hidden');

    renderInterventionProtocolCard(cardOutput, therapy);

    document.getElementById('therapy-active-badge').className = 'metric-pill pill-emerald';
    document.getElementById('therapy-active-badge').textContent = 'ACTIVE SESSION';

    // Show breathing pacer
    const pacer = document.getElementById('breathing-pacer-wrapper');
    pacer.classList.remove('hidden');
    startBreathingCycle();

    showToast('Therapy Mode Activated', therapy.headline || 'Mind reset session initialized.');

  } catch (err) {
    showToast('Therapy Mode Error', err.message);
  } finally {
    btn.disabled = false;
    btn.innerHTML = originalText;
  }
}

function toggleBreathingPacer() {
  const pacer = document.getElementById('breathing-pacer-wrapper');
  if (pacer.classList.contains('hidden')) {
    pacer.classList.remove('hidden');
    startBreathingCycle();
  } else {
    pacer.classList.add('hidden');
    stopBreathingCycle();
  }
}

function startBreathingCycle() {
  stopBreathingCycle();

  const orb = document.getElementById('breathe-orb');
  const cue = document.getElementById('breathe-instruction');
  const timer = document.getElementById('breathe-timer');

  const phases = [
    { name: 'inhale', text: 'Inhale gently through nose...', duration: 4 },
    { name: 'hold', text: 'Hold breath naturally...', duration: 4 },
    { name: 'exhale', text: 'Exhale slowly through mouth...', duration: 4 },
  ];

  let currentPhaseIdx = 0;
  let remainingSec = phases[0].duration;

  const runPhase = () => {
    const p = phases[currentPhaseIdx];
    orb.className = `breathe-orb-outer ${p.name}`;
    cue.textContent = p.text;
    timer.textContent = `${remainingSec}s`;
  };

  runPhase();

  state.pacerTimer = setInterval(() => {
    remainingSec--;
    if (remainingSec <= 0) {
      currentPhaseIdx = (currentPhaseIdx + 1) % phases.length;
      remainingSec = phases[currentPhaseIdx].duration;
    }
    runPhase();
  }, 1000);
}

function stopBreathingCycle() {
  if (state.pacerTimer) {
    clearInterval(state.pacerTimer);
    state.pacerTimer = null;
  }
}

// Therapy Countdown & Reminders
function startTherapyCountdown() {
  if (state.therapyReminderInterval) clearInterval(state.therapyReminderInterval);

  state.therapyReminderInterval = setInterval(() => {
    const toggle = document.getElementById('therapy-reminder-toggle');
    if (!toggle || !toggle.checked) {
      document.getElementById('therapy-countdown-val').textContent = 'Off';
      return;
    }

    const elapsedSec = (Date.now() - state.lastTherapyReminderTs) / 1000;
    const targetSec = state.therapyReminderMins * 60;
    const remaining = Math.max(0, targetSec - elapsedSec);

    const m = Math.floor(remaining / 60);
    const s = Math.floor(remaining % 60);
    document.getElementById('therapy-countdown-val').textContent = `${m}m ${s < 10 ? '0' : ''}${s}s`;

    if (remaining <= 0) {
      triggerScheduledTherapyReminder();
      state.lastTherapyReminderTs = Date.now();
    }
  }, 1000);
}

async function triggerScheduledTherapyReminder() {
  try {
    const res = await fetch(`${API_BASE}/therapy/reminder`);
    const data = await res.json();
    showToast(data.title || 'Therapy Reminder', data.body || 'Take a 2-minute cognitive reset.');
  } catch (err) {
    showToast('Clarity Reminder', 'Time for a 2-minute mind reset. Look away from screen.');
  }
}

function toggleTherapyReminder(enabled) {
  if (enabled) {
    state.lastTherapyReminderTs = Date.now();
    showToast('Reminder Scheduled', `Scheduled reset set for every ${state.therapyReminderMins} mins.`);
  }
}

function updateTherapyReminderInterval(mins) {
  state.therapyReminderMins = parseInt(mins, 10) || 45;
  state.lastTherapyReminderTs = Date.now();
}

// ==========================================================================
// WEEKLY COGNITIVE AUDIT REPORT
// ==========================================================================
async function generateWeeklyAudit() {
  try {
    const res = await fetch(`${API_BASE}/mood/weekly`, { signal: AbortSignal.timeout(12000) });
    if (!res.ok) throw new Error(`Weekly insights returned ${res.status}`);
    const data = await res.json();

    const avg = data.average_mood !== undefined ? data.average_mood : 0;
    const best = data.best_reading !== undefined ? data.best_reading : 0;
    const worst = data.worst_reading !== undefined ? data.worst_reading : 0;
    const summary = data.gemini_summary || 'No weekly summary generated yet.';

    document.getElementById('stat-weekly-avg').textContent = (avg >= 0 ? '+' : '') + avg.toFixed(2);
    document.getElementById('stat-weekly-best').textContent = (best >= 0 ? '+' : '') + best.toFixed(2);
    document.getElementById('stat-weekly-worst').textContent = (worst >= 0 ? '+' : '') + worst.toFixed(2);

    const geminiBox = document.getElementById('weekly-gemini-box');
    const geminiText = document.getElementById('weekly-gemini-text');
    geminiText.textContent = summary;
    geminiBox.classList.remove('hidden');

    showToast('Weekly Audit Ready', 'Cognitive wellness overview synthesized.');

  } catch (err) {
    showToast('Audit Error', err.message);
  }
}

// ==========================================================================
// TOAST NOTIFICATIONS & SYSTEM DESKTOP NOTIFIER
// ==========================================================================
async function triggerTestNotification() {
  try {
    const res = await fetch(`${API_BASE}/notify/test`);
    const data = await res.json();
    showToast('Windows Desktop Toast Sent', data.message || 'System notification triggered.');
  } catch (err) {
    showToast('Desktop Toast Test', 'Simulated in-app notification active.');
  }
}

function showToast(title, body) {
  const container = document.getElementById('toast-container');
  if (!container) return;

  const item = document.createElement('div');
  item.className = 'toast-item';
  item.innerHTML = `
    <div class="toast-icon">
      <i data-lucide="shield" style="width:16px;height:16px;color:var(--status-sky);"></i>
    </div>
    <div class="toast-content">
      <div class="toast-title">${title}</div>
      <div class="toast-body">${body}</div>
    </div>
  `;

  container.appendChild(item);
  if (window.lucide) lucide.createIcons();

  setTimeout(() => {
    item.classList.add('removing');
    setTimeout(() => {
      if (item.parentNode) item.parentNode.removeChild(item);
    }, 300);
  }, 5000);
}
