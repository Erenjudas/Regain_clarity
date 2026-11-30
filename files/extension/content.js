/**
 * Regain Clarity — Privacy-First Content Script
 * Remains completely dormant unless monitoring is explicitly enabled by the user.
 * Extracts only visible post/page text when active; never stores raw page content.
 */

(() => {
  if (window.__regainClarityInjected) return;
  window.__regainClarityInjected = true;

  let isMonitoringActive = false;
  let intervalMs = 10000;
  let scanTimer = null;
  let scrollDebounce = null;
  let lastSentHash = '';

  function simpleHash(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return (h >>> 0).toString(16);
  }

  function isElementVisible(el) {
    if (!el || !el.getBoundingClientRect) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) return false;
    const vw = window.innerWidth || document.documentElement.clientWidth;
    const vh = window.innerHeight || document.documentElement.clientHeight;
    return rect.bottom > 0 && rect.top < vh && rect.right > 0 && rect.left < vw;
  }

  function extractVisibleText() {
    // Skip local dashboard / extension pages
    if (
      location.hostname === 'localhost' && location.port === '3000' ||
      location.protocol === 'chrome-extension:'
    ) {
      return '';
    }

    const candidates = document.querySelectorAll(
      'article, [role="article"], main p, main h1, main h2, main h3, [data-testid="tweetText"], span[dir="auto"]'
    );

    const chunks = [];
    const seen = new Set();

    for (const el of candidates) {
      if (!isElementVisible(el)) continue;
      const txt = (el.innerText || '').replace(/\s+/g, ' ').trim();
      if (txt.length < 20 || txt.length > 1500) continue;
      if (seen.has(txt)) continue;
      seen.add(txt);
      chunks.push(txt);
      if (chunks.join(' ').length >= 2200) break;
    }

    let combined = chunks.join('\n').trim();

    if (combined.length < 30 && document.body) {
      const bodyText = (document.body.innerText || '').replace(/\s+/g, ' ').trim();
      combined = bodyText.slice(0, 2000);
    }

    return combined.slice(0, 2400);
  }

  function sendVisibleContent(force = false) {
    if (!isMonitoringActive) return;
    if (document.visibilityState !== 'visible' && !force) return;

    const text = extractVisibleText();
    if (!text || text.length < 25) return;

    const hash = simpleHash(text.toLowerCase());
    if (!force && hash === lastSentHash) return;
    lastSentHash = hash;

    try {
      chrome.runtime.sendMessage({
        type: 'ANALYZE_VISIBLE_TEXT',
        text,
        domain: location.hostname.replace(/^www\./, ''),
        url: location.href
      });
    } catch (_) {
      // Extension context may have reloaded; stop quietly
      stopLocalLoop();
    }
  }

  function startLocalLoop() {
    stopLocalLoop();
    if (!isMonitoringActive) return;

    // Initial scan shortly after activation
    scanTimer = setInterval(() => {
      sendVisibleContent(false);
    }, intervalMs);

    window.addEventListener('scroll', onScroll, { passive: true });
    sendVisibleContent(false);
  }

  function stopLocalLoop() {
    if (scanTimer) {
      clearInterval(scanTimer);
      scanTimer = null;
    }
    if (scrollDebounce) {
      clearTimeout(scrollDebounce);
      scrollDebounce = null;
    }
    window.removeEventListener('scroll', onScroll);
  }

  function onScroll() {
    if (!isMonitoringActive) return;
    if (scrollDebounce) clearTimeout(scrollDebounce);
    scrollDebounce = setTimeout(() => {
      sendVisibleContent(false);
    }, 1800);
  }

  function syncFromStorage() {
    chrome.storage.local.get(['clarityState'], (res) => {
      const st = res.clarityState;
      const shouldRun = Boolean(st && st.status === 'active');
      if (st && st.intervalSec) {
        intervalMs = Math.max(5, st.intervalSec) * 1000;
      }
      if (shouldRun && !isMonitoringActive) {
        isMonitoringActive = true;
        startLocalLoop();
      } else if (!shouldRun && isMonitoringActive) {
        isMonitoringActive = false;
        stopLocalLoop();
      }
    });
  }

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === 'local' && changes.clarityState) {
      const next = changes.clarityState.newValue;
      const shouldRun = Boolean(next && next.status === 'active');
      if (next && next.intervalSec) {
        const nextMs = Math.max(5, next.intervalSec) * 1000;
        if (nextMs !== intervalMs) {
          intervalMs = nextMs;
          if (shouldRun && isMonitoringActive) startLocalLoop();
        }
      }
      if (shouldRun && !isMonitoringActive) {
        isMonitoringActive = true;
        startLocalLoop();
      } else if (!shouldRun && isMonitoringActive) {
        isMonitoringActive = false;
        stopLocalLoop();
      }
    }
  });

  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg && msg.type === 'EXTRACT_NOW') {
      const text = extractVisibleText();
      sendResponse({
        ok: true,
        text,
        domain: location.hostname.replace(/^www\./, '')
      });
      return true;
    }
    return false;
  });

  // Check initial state — remains dormant unless explicitly active
  syncFromStorage();
})();
