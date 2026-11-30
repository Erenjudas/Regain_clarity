/**
 * Regain Clarity — Background Service Worker (Manifest V3)
 * Coordinates explicit monitoring state, real FastAPI backend calls,
 * session metrics, and non-intrusive intervention thresholds.
 */

const DEFAULT_API_BASE = 'http://localhost:8000/api';
const INTERVENTION_COOLDOWN_MS = 180000; // 3 minutes between prompts

const DEFAULT_STATE = {
  status: 'paused', // 'active' | 'paused' | 'stopped'
  apiBase: DEFAULT_API_BASE,
  intervalSec: 10,
  activeStartedAt: null,
  accumulatedSec: 0,
  postsAnalyzed: 0,
  riskDetections: 0,
  currentDomain: '',
  backendOnline: null,
  lastError: null,
  lastAnalysis: null,
  lastMood: null,
  lastIntervention: null,
  interventionDismissedUntil: 0,
  history: [] // numeric-only session points: { ts, harm, mood, domain, categories }
};

async function getState() {
  const res = await chrome.storage.local.get(['clarityState']);
  return { ...DEFAULT_STATE, ...(res.clarityState || {}) };
}

async function saveState(patch) {
  const current = await getState();
  const next = { ...current, ...patch };
  await chrome.storage.local.set({ clarityState: next });
  updateBadge(next.status);
  return next;
}

function updateBadge(status) {
  if (status === 'active') {
    chrome.action.setBadgeText({ text: 'ON' });
    chrome.action.setBadgeBackgroundColor({ color: '#F2B53A' });
    chrome.action.setBadgeTextColor({ color: '#0B1325' });
  } else {
    chrome.action.setBadgeText({ text: '' });
  }
}

async function getActiveTabDomain() {
  try {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tabs && tabs[0] && tabs[0].url) {
      const url = new URL(tabs[0].url);
      if (url.protocol.startsWith('http')) {
        return url.hostname.replace(/^www\./, '');
      }
      return url.protocol.replace(':', '');
    }
  } catch (_) {}
  return '';
}

async function fetchJson(url, options = {}, timeoutMs = 8000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(url, { ...options, signal: controller.signal });
    const json = await res.json();
    if (!res.ok) {
      throw new Error(json.error || json.detail || `Server returned ${res.status}`);
    }
    // Unwrap uniform { status, data, cached, model_used, error } envelope
    if (json && json.status === 'error') {
      throw new Error(json.error || 'Backend error');
    }
    return json && json.data !== undefined ? json.data : json;
  } finally {
    clearTimeout(timer);
  }
}

async function checkBackendHealth(apiBase) {
  try {
    await fetchJson(`${apiBase}/health`, {}, 3500);
    return { online: true, error: null };
  } catch (err) {
    return { online: false, error: err.message || 'Backend unavailable' };
  }
}

async function refreshMoodState(apiBase) {
  try {
    const data = await fetchJson(`${apiBase}/mood/state`, {}, 5000);
    await saveState({
      lastMood: data.mood || null,
      backendOnline: true,
      lastError: null
    });
    return data;
  } catch (err) {
    await saveState({ backendOnline: false, lastError: err.message });
    return null;
  }
}

function mapCategories(flags = []) {
  const cats = [];
  for (const f of flags) {
    const low = f.toLowerCase();
    if (low.includes('toxic')) cats.push('Harmful language');
    else if (low.includes('doom')) cats.push('Fear-heavy content');
    else if (low.includes('rage')) cats.push('Outrage triggers');
    else if (low.includes('misinfo')) cats.push('Unverified claims');
  }
  return cats;
}

async function analyzeTextWithBackend(text, domain, forceInterveneCheck = false) {
  const st = await getState();
  if (!text || text.trim().length < 15) return st;

  try {
    // 1. Analyze content via existing backend (also ingests sentiment into MoodTracker)
    const contentData = await fetchJson(
      `${st.apiBase}/analyze/content`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text })
      },
      12000
    );

    // 2. Fetch updated mood state from backend
    let moodPayload = null;
    try {
      const moodRes = await fetchJson(`${st.apiBase}/mood/state`, {}, 5000);
      moodPayload = moodRes.mood || null;
    } catch (_) {}

    const harmScore = Number(contentData.harm_score || 0);
    const flags = Array.isArray(contentData.flags) ? contentData.flags : [];
    const isRisk = flags.length > 0 || harmScore >= 0.45;
    const isSpiraling = Boolean(moodPayload && moodPayload.is_spiraling);

    // 3. Respect backend intervention thresholds & cooldown
    let intervention = st.lastIntervention;
    const now = Date.now();
    const cooldownPassed = now > (st.interventionDismissedUntil || 0);

    if ((isRisk || isSpiraling || forceInterveneCheck) && cooldownPassed) {
      try {
        const ivRes = await fetchJson(
          `${st.apiBase}/intervene`,
          {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text })
          },
          15000
        );
        if (ivRes && ivRes.intervene && ivRes.intervention) {
          intervention = {
            ...ivRes.intervention,
            triggeredAt: now
          };
        }
      } catch (_) {}
    }

    const categories = mapCategories(flags);
    const historyPoint = {
      ts: now,
      harm: Number(harmScore.toFixed(3)),
      mood: moodPayload ? Number((moodPayload.compound_score || 0).toFixed(3)) : null,
      domain: domain || st.currentDomain || 'web',
      categories
    };

    const nextHistory = [...(st.history || []), historyPoint].slice(-40);

    return await saveState({
      backendOnline: true,
      lastError: null,
      currentDomain: domain || st.currentDomain,
      postsAnalyzed: (st.postsAnalyzed || 0) + 1,
      riskDetections: (st.riskDetections || 0) + (isRisk ? 1 : 0),
      lastAnalysis: {
        ...contentData,
        ts: now,
        domain: domain || st.currentDomain
      },
      lastMood: moodPayload || st.lastMood,
      lastIntervention: intervention,
      history: nextHistory
    });
  } catch (err) {
    return await saveState({
      backendOnline: false,
      lastError: err.message || 'Unable to reach Regain Clarity backend'
    });
  }
}

async function startMonitoring() {
  const st = await getState();
  const domain = await getActiveTabDomain();
  const now = Date.now();

  const next = await saveState({
    status: 'active',
    activeStartedAt: st.status === 'active' && st.activeStartedAt ? st.activeStartedAt : now,
    currentDomain: domain || st.currentDomain,
    lastError: null
  });

  chrome.alarms.create('clarityTick', { periodInMinutes: 1 });
  refreshMoodState(next.apiBase);
  return next;
}

async function pauseMonitoring() {
  const st = await getState();
  let accumulated = st.accumulatedSec || 0;
  if (st.status === 'active' && st.activeStartedAt) {
    accumulated += Math.floor((Date.now() - st.activeStartedAt) / 1000);
  }
  chrome.alarms.clear('clarityTick');
  return await saveState({
    status: 'paused',
    activeStartedAt: null,
    accumulatedSec: accumulated
  });
}

async function stopMonitoring() {
  chrome.alarms.clear('clarityTick');
  return await saveState({
    status: 'stopped',
    activeStartedAt: null,
    accumulatedSec: 0,
    lastIntervention: null
  });
}

chrome.runtime.onInstalled.addListener(async () => {
  const existing = await chrome.storage.local.get(['clarityState']);
  if (!existing.clarityState) {
    await chrome.storage.local.set({ clarityState: DEFAULT_STATE });
  }
  const st = await getState();
  updateBadge(st.status);
});

chrome.alarms.onAlarm.addListener(async (alarm) => {
  if (alarm.name === 'clarityTick') {
    const st = await getState();
    if (st.status === 'active') {
      await refreshMoodState(st.apiBase);
    }
  }
});

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    if (!msg || !msg.type) {
      sendResponse({ ok: false });
      return;
    }

    switch (msg.type) {
      case 'GET_STATE': {
        const st = await getState();
        const domain = await getActiveTabDomain();
        const health = await checkBackendHealth(st.apiBase);
        const updated = await saveState({
          currentDomain: domain || st.currentDomain,
          backendOnline: health.online,
          lastError: health.error
        });
        sendResponse({ ok: true, state: updated });
        break;
      }

      case 'START_MONITORING': {
        const st = await startMonitoring();
        sendResponse({ ok: true, state: st });
        break;
      }

      case 'PAUSE_MONITORING': {
        const st = await pauseMonitoring();
        sendResponse({ ok: true, state: st });
        break;
      }

      case 'STOP_MONITORING': {
        const st = await stopMonitoring();
        sendResponse({ ok: true, state: st });
        break;
      }

      case 'ANALYZE_VISIBLE_TEXT': {
        const st = await getState();
        if (st.status !== 'active') {
          sendResponse({ ok: false, skipped: 'monitoring_not_active' });
          return;
        }
        const updated = await analyzeTextWithBackend(msg.text, msg.domain, false);
        sendResponse({ ok: true, state: updated });
        break;
      }

      case 'ANALYZE_CURRENT_TAB_NOW': {
        const st = await getState();
        if (st.status !== 'active') {
          sendResponse({ ok: false, error: 'Enable monitoring first to analyze this page.' });
          return;
        }
        try {
          const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
          const tab = tabs && tabs[0];
          if (!tab || !tab.id) {
            sendResponse({ ok: false, error: 'No active browser tab found.' });
            return;
          }
          const resp = await chrome.tabs.sendMessage(tab.id, { type: 'EXTRACT_NOW' });
          if (resp && resp.text) {
            const updated = await analyzeTextWithBackend(resp.text, resp.domain, true);
            sendResponse({ ok: true, state: updated });
          } else {
            sendResponse({ ok: false, error: 'No readable content on this page.' });
          }
        } catch (err) {
          sendResponse({
            ok: false,
            error: 'Reload the webpage once so Regain Clarity can read visible text.'
          });
        }
        break;
      }

      case 'TRIGGER_THERAPY': {
        const st = await getState();
        try {
          const data = await fetchJson(`${st.apiBase}/therapy/session`, {}, 10000);
          const therapy = data.therapy || null;
          if (therapy) {
            await saveState({
              lastIntervention: { ...therapy, triggeredAt: Date.now() },
              lastMood: data.mood || st.lastMood,
              backendOnline: true,
              lastError: null
            });
          }
          sendResponse({ ok: true, therapy });
        } catch (err) {
          sendResponse({ ok: false, error: err.message });
        }
        break;
      }

      case 'DISMISS_INTERVENTION': {
        const updated = await saveState({
          lastIntervention: null,
          interventionDismissedUntil: Date.now() + INTERVENTION_COOLDOWN_MS
        });
        sendResponse({ ok: true, state: updated });
        break;
      }

      case 'CLEAR_HISTORY': {
        const updated = await saveState({
          postsAnalyzed: 0,
          riskDetections: 0,
          lastAnalysis: null,
          lastIntervention: null,
          history: []
        });
        sendResponse({ ok: true, state: updated });
        break;
      }

      case 'UPDATE_SETTINGS': {
        const patch = {};
        if (msg.apiBase) patch.apiBase = msg.apiBase.replace(/\/+$/, '');
        if (msg.intervalSec) patch.intervalSec = Math.max(5, Math.min(60, Number(msg.intervalSec)));
        const updated = await saveState(patch);
        sendResponse({ ok: true, state: updated });
        break;
      }

      default:
        sendResponse({ ok: false, error: 'Unknown message type' });
    }
  })();

  return true;
});
