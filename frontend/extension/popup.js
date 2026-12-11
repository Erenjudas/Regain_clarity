/**
 * Regain Clarity — Extension Popup Controller
 * Connects directly to background.js and real FastAPI backend responses.
 * Never fabricates monitoring status, insights, or chart history.
 */

let currentState = null;
let durationTimer = null;
let breatheTimer = null;
let breatheActive = false;

const els = {
  headerDot: document.getElementById('header-status-dot'),
  headerText: document.getElementById('header-status-text'),
  offlineBanner: document.getElementById('backend-offline-banner'),
  monitorToggle: document.getElementById('monitor-toggle'),
  monitorHeading: document.getElementById('monitor-heading'),
  monitorDesc: document.getElementById('monitor-description'),
  metaDomain: document.getElementById('meta-domain'),
  metaDuration: document.getElementById('meta-duration'),
  metaCount: document.getElementById('meta-count'),
  metaState: document.getElementById('meta-state'),
  btnCheckNow: document.getElementById('btn-check-now'),
  btnStopNow: document.getElementById('btn-stop-now'),

  ivCard: document.getElementById('intervention-card'),
  ivTitle: document.getElementById('iv-title'),
  ivBody: document.getElementById('iv-body'),

  insightRiskPill: document.getElementById('insight-risk-pill'),
  insightEmpty: document.getElementById('insight-empty'),
  insightSignals: document.getElementById('insight-signals'),
  insightWhy: document.getElementById('insight-why'),

  graphsEmpty: document.getElementById('graphs-empty'),
  graphsContent: document.getElementById('graphs-content'),
  insightsRange: document.getElementById('insights-range'),
  categoriesTotal: document.getElementById('categories-total'),
  categoriesBars: document.getElementById('categories-bars'),
  insDuration: document.getElementById('ins-duration'),
  insCount: document.getElementById('ins-count'),

  breatheCircle: document.getElementById('breathe-circle'),
  breathePhase: document.getElementById('breathe-phase'),
  breatheCount: document.getElementById('breathe-count'),
  btnBreatheToggle: document.getElementById('btn-breathe-toggle'),
  cbtBox: document.getElementById('cbt-box'),
  cbtTitle: document.getElementById('cbt-title'),
  cbtSteps: document.getElementById('cbt-steps'),

  settingApiBase: document.getElementById('setting-api-base'),
  settingInterval: document.getElementById('setting-interval')
};

function sendBg(msg) {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage(msg, (resp) => {
      resolve(resp || { ok: false });
    });
  });
}

function formatDuration(sec) {
  const s = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

function getLiveDurationSec(st) {
  if (!st) return 0;
  let total = st.accumulatedSec || 0;
  if (st.status === 'active' && st.activeStartedAt) {
    total += Math.floor((Date.now() - st.activeStartedAt) / 1000);
  }
  return total;
}

function switchView(viewName) {
  document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
  const target = document.getElementById(`view-${viewName}`);
  if (target) target.classList.add('active');

  document.querySelectorAll('.tab-btn').forEach((b) => {
    b.classList.toggle('active', b.dataset.view === viewName);
  });

  if (viewName === 'insights' && currentState) {
    renderGraphs(currentState);
  }
}

function computeContentStateLabel(st) {
  const analysis = st.lastAnalysis;
  const mood = st.lastMood;
  if (!analysis && !mood) {
    return { label: 'Waiting', cls: '' };
  }
  const harm = Number(analysis?.harm_score || 0);
  const spiraling = Boolean(mood?.is_spiraling);
  if (spiraling || harm >= 0.65) {
    return { label: 'Take a Pause', cls: 'pause' };
  }
  if (harm >= 0.35 || (analysis?.flags && analysis.flags.length > 0)) {
    return { label: 'Elevated', cls: 'elevated' };
  }
  return { label: 'Calm', cls: 'calm' };
}

function buildFriendlySignals(st) {
  const a = st.lastAnalysis;
  const m = st.lastMood;
  if (!a) return [];

  const candidates = [];

  if (a.toxicity > 0.05) {
    candidates.push({
      label: 'Harmful language',
      val: Math.min(1, Number(a.toxicity)),
      tip: 'Hostile, insulting, or aggressive phrasing.'
    });
  }
  if (a.doom_score > 0.05) {
    candidates.push({
      label: 'Fear-heavy content',
      val: Math.min(1, Number(a.doom_score)),
      tip: 'Crisis or catastrophe framing that can heighten anxiety.'
    });
  }
  if (a.rage_bait_score > 0.05) {
    candidates.push({
      label: 'Outrage triggers',
      val: Math.min(1, Number(a.rage_bait_score)),
      tip: 'Urgent or provocative wording designed to spark anger.'
    });
  }
  if (a.misinfo_risk > 0.05) {
    candidates.push({
      label: 'Unverified claims',
      val: Math.min(1, Number(a.misinfo_risk)),
      tip: 'Patterns common in unverified or sensational claims.'
    });
  }
  if (Number(a.sentiment_score || 0) < -0.15) {
    candidates.push({
      label: 'Negative tone',
      val: Math.min(1, Math.abs(Number(a.sentiment_score))),
      tip: 'Overall emotional tone leans negative.'
    });
  }
  if (m && Number(m.mood_drop_pct || 0) > 0.15) {
    candidates.push({
      label: 'Mood declining',
      val: Math.min(1, Number(m.mood_drop_pct)),
      tip: 'Your recent mood readings dipped below your baseline.'
    });
  }
  if (m && m.is_spiraling) {
    candidates.push({
      label: 'Stress pattern detected',
      val: 0.85,
      tip: 'Sustained negative drift observed across recent items.'
    });
  }

  candidates.sort((x, y) => y.val - x.val);
  return candidates.slice(0, 4);
}

function renderState(st) {
  currentState = st;
  const isActive = st.status === 'active';

  // Header status
  els.headerDot.className = `status-dot ${isActive ? 'active' : 'paused'}`;
  els.headerText.textContent = isActive ? 'Monitoring Active' : 'Monitoring Paused';

  // Offline banner
  els.offlineBanner.classList.toggle('hidden', st.backendOnline !== false);

  // Main monitoring card
  els.monitorToggle.checked = isActive;
  els.monitorHeading.textContent = isActive ? 'Monitoring Active' : 'Monitoring Paused';
  els.monitorDesc.textContent = isActive
    ? "We're checking the content you see for patterns that may increase stress."
    : 'Your screen is not being monitored while monitoring is paused. Monitoring only works while you have enabled it.';

  els.metaDomain.textContent = st.currentDomain || 'No active site';
  const durStr = formatDuration(getLiveDurationSec(st));
  els.metaDuration.textContent = durStr;
  els.metaCount.textContent = String(st.postsAnalyzed || 0);

  const cState = computeContentStateLabel(st);
  els.metaState.textContent = cState.label;
  els.metaState.className = `state-badge ${cState.cls}`;

  els.btnCheckNow.disabled = !isActive;

  // Smart Intervention card
  if (st.lastIntervention && (st.lastIntervention.headline || st.lastIntervention.why)) {
    els.ivCard.classList.remove('hidden');
    els.ivTitle.textContent = 'A moment to reset';
    els.ivBody.textContent =
      st.lastIntervention.headline ||
      "Your feed has included several stress-heavy posts recently. You don't need to keep scrolling right now.";
  } else {
    els.ivCard.classList.add('hidden');
  }

  // Recent Insight card
  if (!st.lastAnalysis) {
    els.insightRiskPill.textContent = 'No data';
    els.insightRiskPill.className = 'risk-pill';
    els.insightEmpty.classList.remove('hidden');
    els.insightSignals.classList.add('hidden');
    els.insightWhy.classList.add('hidden');
  } else {
    const harm = Number(st.lastAnalysis.harm_score || 0);
    els.insightEmpty.classList.add('hidden');

    if (harm >= 0.45 || (st.lastAnalysis.flags && st.lastAnalysis.flags.length > 0)) {
      els.insightRiskPill.textContent = `Elevated (${Math.round(harm * 100)}%)`;
      els.insightRiskPill.className = 'risk-pill elevated';
    } else {
      els.insightRiskPill.textContent = `Calm (${Math.round(harm * 100)}%)`;
      els.insightRiskPill.className = 'risk-pill calm';
    }

    const signals = buildFriendlySignals(st);
    if (signals.length === 0) {
      els.insightSignals.innerHTML =
        '<div class="empty-state" style="padding:6px 0;">No concerning stress signals in the latest check.</div>';
    } else {
      els.insightSignals.innerHTML = signals
        .map((sig) => {
          const pct = Math.round(sig.val * 100);
          const color = sig.val >= 0.45 ? '#F2B53A' : '#A9CDBE';
          return `
            <div class="signal-item" title="${sig.tip}">
              <div class="signal-row">
                <span class="signal-name">${sig.label}</span>
                <span class="signal-pct">${pct}%</span>
              </div>
              <div class="signal-track">
                <div class="signal-fill" style="width:${pct}%;background:${color};"></div>
              </div>
            </div>
          `;
        })
        .join('');
    }
    els.insightSignals.classList.remove('hidden');

    if (st.lastIntervention && st.lastIntervention.content_explanation) {
      els.insightWhy.textContent = `Why this matters: ${st.lastIntervention.content_explanation}`;
      els.insightWhy.classList.remove('hidden');
    } else {
      els.insightWhy.classList.add('hidden');
    }
  }

  // Insights footer stats
  els.insDuration.textContent = durStr;
  els.insCount.textContent = String(st.postsAnalyzed || 0);

  // Settings inputs
  if (document.activeElement !== els.settingApiBase) {
    els.settingApiBase.value = st.apiBase || 'http://localhost:8000/api';
  }
  if (document.activeElement !== els.settingInterval) {
    els.settingInterval.value = String(st.intervalSec || 10);
  }

  if (document.getElementById('view-insights').classList.contains('active')) {
    renderGraphs(st);
  }
}

/* ── Lightweight Real-Data Canvas Graphs ────────────────────────────────── */

function drawLineChart(canvasId, tooltipId, values, opts) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const padL = 28;
  const padR = 10;
  const padT = 10;
  const padB = 18;
  const gw = w - padL - padR;
  const gh = h - padT - padB;

  // Minimal grid lines
  ctx.strokeStyle = 'rgba(11, 19, 37, 0.08)';
  ctx.lineWidth = 1;
  [0, 0.5, 1].forEach((t) => {
    const y = padT + t * gh;
    ctx.beginPath();
    ctx.moveTo(padL, y);
    ctx.lineTo(w - padR, y);
    ctx.stroke();
  });

  // Axis labels
  ctx.fillStyle = 'rgba(11, 19, 37, 0.55)';
  ctx.font = '10px "IBM Plex Sans", sans-serif';
  ctx.fillText(opts.topLabel, 2, padT + 7);
  ctx.fillText(opts.bottomLabel, 2, h - padB);

  if (!values.length) return;

  const mapY = (v) => {
    const norm = Math.max(0, Math.min(1, (v - opts.min) / (opts.max - opts.min)));
    return padT + (1 - norm) * gh;
  };
  const mapX = (i) => (values.length === 1 ? padL + gw / 2 : padL + (i / (values.length - 1)) * gw);

  const pts = values.map((v, i) => ({ x: mapX(i), y: mapY(v), v }));

  // Subtle fill
  if (pts.length > 1) {
    ctx.beginPath();
    ctx.moveTo(pts[0].x, pts[0].y);
    pts.forEach((p) => ctx.lineTo(p.x, p.y));
    ctx.lineTo(pts[pts.length - 1].x, padT + gh);
    ctx.lineTo(pts[0].x, padT + gh);
    ctx.closePath();
    ctx.fillStyle = opts.fill;
    ctx.fill();
  }

  // Stroke
  ctx.beginPath();
  ctx.moveTo(pts[0].x, pts[0].y);
  pts.forEach((p) => ctx.lineTo(p.x, p.y));
  ctx.strokeStyle = opts.stroke;
  ctx.lineWidth = 2;
  ctx.stroke();

  // Points
  pts.forEach((p, idx) => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, idx === pts.length - 1 ? 3.5 : 2.3, 0, Math.PI * 2);
    ctx.fillStyle = idx === pts.length - 1 ? '#F2B53A' : opts.stroke;
    ctx.fill();
  });

  // Hover tooltip
  const tip = document.getElementById(tooltipId);
  canvas.onmousemove = (e) => {
    if (!pts.length || !tip) return;
    const rect = canvas.getBoundingClientRect();
    const rx = ((e.clientX - rect.left) / rect.width) * w;
    let nearest = pts[0];
    let bestDist = Infinity;
    pts.forEach((p) => {
      const d = Math.abs(p.x - rx);
      if (d < bestDist) {
        bestDist = d;
        nearest = p;
      }
    });
    tip.textContent = opts.formatTip(nearest.v);
    tip.classList.remove('hidden');
  };
  canvas.onmouseleave = () => {
    if (tip) tip.classList.add('hidden');
  };
}

function renderGraphs(st) {
  const rawHistory = st.history || [];
  const range = els.insightsRange.value;
  const items = range === 'recent' ? rawHistory.slice(-12) : rawHistory;

  if (!items.length) {
    els.graphsEmpty.classList.remove('hidden');
    els.graphsContent.classList.add('hidden');
    return;
  }

  els.graphsEmpty.classList.add('hidden');
  els.graphsContent.classList.remove('hidden');

  const riskVals = items.map((x) => Number(x.harm || 0));
  drawLineChart('chart-risk', 'tooltip-risk', riskVals, {
    min: 0,
    max: 1,
    topLabel: '100%',
    bottomLabel: '0%',
    stroke: '#F2B53A',
    fill: 'rgba(242, 181, 58, 0.16)',
    formatTip: (v) => `Risk: ${Math.round(v * 100)}%`
  });

  const moodVals = items.map((x) => x.mood).filter((v) => v !== null && v !== undefined);
  const moodBlock = document.getElementById('mood-graph-block');
  if (moodVals.length > 0) {
    moodBlock.classList.remove('hidden');
    drawLineChart('chart-mood', 'tooltip-mood', moodVals, {
      min: -1,
      max: 1,
      topLabel: '+1',
      bottomLabel: '-1',
      stroke: '#0B1325',
      fill: 'rgba(169, 205, 190, 0.35)',
      formatTip: (v) => `Mood: ${v >= 0 ? '+' : ''}${v.toFixed(2)}`
    });
  } else {
    moodBlock.classList.add('hidden');
  }

  // Categories breakdown
  const counts = {};
  let totalFlagged = 0;
  items.forEach((item) => {
    (item.categories || []).forEach((cat) => {
      counts[cat] = (counts[cat] || 0) + 1;
      totalFlagged++;
    });
  });

  els.categoriesTotal.textContent = `${totalFlagged} pattern${totalFlagged === 1 ? '' : 's'}`;
  const entries = Object.entries(counts).sort((a, b) => b[1] - a[1]);

  if (!entries.length) {
    els.categoriesBars.innerHTML =
      '<div class="empty-state" style="padding:6px 0;">No stress patterns flagged in this range.</div>';
  } else {
    const maxCount = entries[0][1];
    els.categoriesBars.innerHTML = entries
      .map(([name, count]) => {
        const pct = Math.round((count / maxCount) * 100);
        return `
          <div class="signal-item">
            <div class="signal-row">
              <span class="signal-name">${name}</span>
              <span class="signal-pct">${count}</span>
            </div>
            <div class="signal-track">
              <div class="signal-fill" style="width:${pct}%;background:#A9CDBE;"></div>
            </div>
          </div>
        `;
      })
      .join('');
  }
}

/* ── Guided Breathing ───────────────────────────────────────────────────── */

function stopBreathing() {
  breatheActive = false;
  if (breatheTimer) {
    clearInterval(breatheTimer);
    breatheTimer = null;
  }
  els.breatheCircle.className = 'breathe-circle';
  els.breathePhase.textContent = 'Ready';
  els.breatheCount.textContent = '4s';
  els.btnBreatheToggle.textContent = 'Start Breathing';
}

function startBreathing() {
  stopBreathing();
  breatheActive = true;
  els.btnBreatheToggle.textContent = 'Pause Breathing';

  const phases = [
    { cls: 'inhale', label: 'Inhale', sec: 4 },
    { cls: 'hold', label: 'Hold', sec: 4 },
    { cls: 'exhale', label: 'Exhale', sec: 4 }
  ];
  let idx = 0;
  let rem = phases[0].sec;

  const paint = () => {
    const p = phases[idx];
    els.breatheCircle.className = `breathe-circle ${p.cls}`;
    els.breathePhase.textContent = p.label;
    els.breatheCount.textContent = `${rem}s`;
  };
  paint();

  breatheTimer = setInterval(() => {
    rem--;
    if (rem <= 0) {
      idx = (idx + 1) % phases.length;
      rem = phases[idx].sec;
    }
    paint();
  }, 1000);
}

/* ── Event Bindings ─────────────────────────────────────────────────────── */

document.querySelectorAll('.tab-btn').forEach((btn) => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});

document.getElementById('btn-settings').addEventListener('click', () => switchView('settings'));
document.getElementById('btn-close-settings').addEventListener('click', () => switchView('overview'));

els.monitorToggle.addEventListener('change', async (e) => {
  const type = e.target.checked ? 'START_MONITORING' : 'PAUSE_MONITORING';
  const resp = await sendBg({ type });
  if (resp.ok && resp.state) renderState(resp.state);
});

els.btnStopNow.addEventListener('click', async () => {
  const resp = await sendBg({ type: 'STOP_MONITORING' });
  if (resp.ok && resp.state) renderState(resp.state);
});

els.btnCheckNow.addEventListener('click', async () => {
  const orig = els.btnCheckNow.textContent;
  els.btnCheckNow.disabled = true;
  els.btnCheckNow.textContent = 'Checking...';
  const resp = await sendBg({ type: 'ANALYZE_CURRENT_TAB_NOW' });
  els.btnCheckNow.textContent = orig;
  if (resp.ok && resp.state) {
    renderState(resp.state);
  } else if (resp.error) {
    els.insightEmpty.textContent = resp.error;
    els.insightEmpty.classList.remove('hidden');
  }
  els.btnCheckNow.disabled = currentState?.status !== 'active';
});

document.getElementById('btn-iv-pause').addEventListener('click', async () => {
  const resp = await sendBg({ type: 'PAUSE_MONITORING' });
  if (resp.ok && resp.state) renderState(resp.state);
  switchView('reset');
});

document.getElementById('btn-iv-breathe').addEventListener('click', () => {
  switchView('reset');
  startBreathing();
});

document.getElementById('btn-iv-dismiss').addEventListener('click', async () => {
  const resp = await sendBg({ type: 'DISMISS_INTERVENTION' });
  if (resp.ok && resp.state) renderState(resp.state);
});

els.insightsRange.addEventListener('change', () => {
  if (currentState) renderGraphs(currentState);
});

els.btnBreatheToggle.addEventListener('click', () => {
  if (breatheActive) stopBreathing();
  else startBreathing();
});

document.getElementById('btn-fetch-cbt').addEventListener('click', async () => {
  const btn = document.getElementById('btn-fetch-cbt');
  btn.disabled = true;
  btn.textContent = 'Loading...';
  const resp = await sendBg({ type: 'TRIGGER_THERAPY' });
  btn.disabled = false;
  btn.textContent = 'Get Suggestion';

  if (resp.ok && resp.therapy) {
    els.cbtBox.classList.remove('hidden');
    els.cbtTitle.textContent = resp.therapy.technique_name || 'Grounding Exercise';
    const steps = Array.isArray(resp.therapy.steps) ? resp.therapy.steps : [];
    els.cbtSteps.innerHTML = steps.map((s) => `<li>${s}</li>`).join('');
  }
});

document.getElementById('btn-save-settings').addEventListener('click', async () => {
  const resp = await sendBg({
    type: 'UPDATE_SETTINGS',
    apiBase: els.settingApiBase.value.trim(),
    intervalSec: els.settingInterval.value
  });
  if (resp.ok && resp.state) {
    renderState(resp.state);
    switchView('overview');
  }
});

document.getElementById('btn-clear-history').addEventListener('click', async () => {
  const resp = await sendBg({ type: 'CLEAR_HISTORY' });
  if (resp.ok && resp.state) renderState(resp.state);
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area === 'local' && changes.clarityState && changes.clarityState.newValue) {
    renderState(changes.clarityState.newValue);
  }
});

document.addEventListener('DOMContentLoaded', async () => {
  const resp = await sendBg({ type: 'GET_STATE' });
  if (resp.ok && resp.state) {
    renderState(resp.state);
  }

  durationTimer = setInterval(() => {
    if (currentState && currentState.status === 'active') {
      const dur = formatDuration(getLiveDurationSec(currentState));
      els.metaDuration.textContent = dur;
      els.insDuration.textContent = dur;
    }
  }, 1000);
});
