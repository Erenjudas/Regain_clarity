/**
 * Regain Clarity — Floating Screen-Sharing Control Bar
 * Google Meet-style compact, draggable floating toolbar using Shadow DOM
 * Styled with the Regain Clarity Editorial Design System.
 */

(() => {
  if (window.__regainClarityFloatingBarInjected) return;
  if (location.protocol === 'chrome-extension:') return;
  window.__regainClarityFloatingBarInjected = true;

  let activeStream = null;
  let isMinimized = false;

  // Create host element
  const host = document.createElement('div');
  host.id = 'regain-clarity-floating-bar-host';
  host.style.cssText = 'all: initial; position: fixed; z-index: 999999; bottom: 20px; left: 50%; transform: translateX(-50%);';
  document.documentElement.appendChild(host);

  const shadow = host.attachShadow({ mode: 'open' });

  const style = document.createElement('style');
  style.textContent = `
    :host {
      --cream: #F5F3EA;
      --ivory: #FAF6ED;
      --indigo: #0B1325;
      --indigo-soft: rgba(11, 19, 37, 0.68);
      --indigo-muted: rgba(11, 19, 37, 0.48);
      --border: rgba(11, 19, 37, 0.14);
      --border-strong: rgba(11, 19, 37, 0.22);
      --celadon: #A9CDBE;
      --celadon-soft: rgba(169, 205, 190, 0.32);
      --gold: #F2B53A;
      --danger: #D94848;
      --danger-soft: rgba(217, 72, 72, 0.12);
      --font-sans: 'IBM Plex Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
      font-family: var(--font-sans);
    }

    * {
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }

    .bar {
      display: flex;
      align-items: center;
      gap: 10px;
      padding: 8px 12px;
      background: var(--ivory);
      color: var(--indigo);
      border: 1px solid var(--border-strong);
      border-radius: 999px;
      box-shadow: 0 10px 28px rgba(11, 19, 37, 0.16), 0 2px 6px rgba(11, 19, 37, 0.08);
      font-family: var(--font-sans);
      font-size: 12.5px;
      line-height: 1;
      user-select: none;
      white-space: nowrap;
      transition: box-shadow 0.2s ease, opacity 0.2s ease;
    }

    .bar.hidden {
      display: none;
    }

    .drag-handle {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 18px;
      height: 24px;
      color: var(--indigo-muted);
      cursor: grab;
      border-radius: 6px;
      flex-shrink: 0;
    }

    .drag-handle:hover {
      color: var(--indigo);
      background: rgba(11, 19, 37, 0.05);
    }

    .drag-handle:active {
      cursor: grabbing;
    }

    .status {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 4px 10px;
      border-radius: 999px;
      background: var(--cream);
      border: 1px solid var(--border);
      font-weight: 500;
      font-size: 12px;
      color: var(--indigo-soft);
    }

    .status.sharing {
      background: var(--danger-soft);
      border-color: rgba(217, 72, 72, 0.28);
      color: var(--danger);
    }

    .dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--celadon);
      flex-shrink: 0;
    }

    .status.sharing .dot {
      background: var(--danger);
      animation: pulse 1.4s ease-in-out infinite;
    }

    @keyframes pulse {
      0%, 100% {
        transform: scale(1);
        opacity: 1;
        box-shadow: 0 0 0 0 rgba(217, 72, 72, 0.55);
      }
      50% {
        transform: scale(1.15);
        opacity: 0.85;
        box-shadow: 0 0 0 5px rgba(217, 72, 72, 0);
      }
    }

    .divider {
      width: 1px;
      height: 18px;
      background: var(--border);
    }

    .btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 6px 12px;
      border-radius: 999px;
      border: 1px solid transparent;
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: background 0.15s ease, transform 0.1s ease, border-color 0.15s ease;
    }

    .btn:active {
      transform: scale(0.97);
    }

    .btn-primary {
      background: var(--indigo);
      color: var(--ivory);
    }

    .btn-primary:hover {
      background: #16223d;
    }

    .btn-stop {
      background: var(--danger);
      color: #ffffff;
    }

    .btn-stop:hover {
      background: #c23b3b;
    }

    .btn-ghost {
      background: transparent;
      color: var(--indigo-soft);
      border-color: var(--border);
      padding: 6px 10px;
    }

    .btn-ghost:hover {
      background: var(--cream);
      color: var(--indigo);
      border-color: var(--border-strong);
    }

    .btn.hidden {
      display: none;
    }

    /* Minimized corner pill */
    .mini-pill {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 7px 12px;
      background: var(--ivory);
      color: var(--indigo);
      border: 1px solid var(--border-strong);
      border-radius: 999px;
      box-shadow: 0 6px 18px rgba(11, 19, 37, 0.16);
      font-family: var(--font-sans);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      user-select: none;
    }

    .mini-pill:hover {
      background: var(--cream);
    }

    .mini-pill.hidden {
      display: none;
    }

    .mini-pill.sharing .dot {
      background: var(--danger);
      animation: pulse 1.4s ease-in-out infinite;
    }
  `;

  const container = document.createElement('div');
  container.innerHTML = `
    <div class="bar" id="rc-bar" role="region" aria-label="Screen Sharing Controls">
      <div class="drag-handle" id="rc-drag" title="Drag to move">
        <svg width="10" height="14" viewBox="0 0 10 14" fill="currentColor" aria-hidden="true">
          <circle cx="2.5" cy="2.5" r="1.3"/><circle cx="7.5" cy="2.5" r="1.3"/>
          <circle cx="2.5" cy="7" r="1.3"/><circle cx="7.5" cy="7" r="1.3"/>
          <circle cx="2.5" cy="11.5" r="1.3"/><circle cx="7.5" cy="11.5" r="1.3"/>
        </svg>
      </div>

      <div class="status" id="rc-status">
        <span class="dot"></span>
        <span id="rc-status-text">Ready to Share</span>
      </div>

      <div class="divider"></div>

      <button type="button" class="btn btn-primary" id="rc-start-btn">Start Sharing</button>
      <button type="button" class="btn btn-stop hidden" id="rc-stop-btn">Stop Sharing</button>
      <button type="button" class="btn btn-ghost" id="rc-hide-btn" title="Minimize toolbar">Hide</button>
    </div>

    <button type="button" class="mini-pill hidden" id="rc-mini-pill" title="Restore Screen Sharing Controls">
      <span class="dot"></span>
      <span>Clarity Share</span>
    </button>
  `;

  shadow.appendChild(style);
  shadow.appendChild(container);

  const bar = shadow.getElementById('rc-bar');
  const dragHandle = shadow.getElementById('rc-drag');
  const statusEl = shadow.getElementById('rc-status');
  const statusText = shadow.getElementById('rc-status-text');
  const startBtn = shadow.getElementById('rc-start-btn');
  const stopBtn = shadow.getElementById('rc-stop-btn');
  const hideBtn = shadow.getElementById('rc-hide-btn');
  const miniPill = shadow.getElementById('rc-mini-pill');

  function setSharingUI(isSharing) {
    if (isSharing) {
      statusEl.classList.add('sharing');
      miniPill.classList.add('sharing');
      statusText.textContent = 'Sharing Screen';
      startBtn.classList.add('hidden');
      stopBtn.classList.remove('hidden');
    } else {
      statusEl.classList.remove('sharing');
      miniPill.classList.remove('sharing');
      statusText.textContent = 'Ready to Share';
      startBtn.classList.remove('hidden');
      stopBtn.classList.add('hidden');
    }
  }

  function stopSharing() {
    if (activeStream) {
      activeStream.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch (_) {}
      });
      activeStream = null;
    }
    setSharingUI(false);
  }

  async function startSharing() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getDisplayMedia) {
      statusText.textContent = 'Screen share unsupported';
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: true
      });
      activeStream = stream;
      setSharingUI(true);

      // Reset UI if user stops sharing from browser's native bar
      stream.getTracks().forEach((track) => {
        track.addEventListener('ended', () => {
          if (activeStream === stream) {
            stopSharing();
          }
        });
      });
    } catch (err) {
      // User cancelled or permission denied — stay idle cleanly
      setSharingUI(false);
    }
  }

  startBtn.addEventListener('click', startSharing);
  stopBtn.addEventListener('click', stopSharing);

  hideBtn.addEventListener('click', () => {
    isMinimized = true;
    bar.classList.add('hidden');
    miniPill.classList.remove('hidden');
    // Snap to bottom-right corner when minimized
    host.style.left = 'auto';
    host.style.right = '20px';
    host.style.bottom = '20px';
    host.style.top = 'auto';
    host.style.transform = 'none';
  });

  miniPill.addEventListener('click', () => {
    isMinimized = false;
    miniPill.classList.add('hidden');
    bar.classList.remove('hidden');
    // Restore to bottom-center
    host.style.left = '50%';
    host.style.right = 'auto';
    host.style.bottom = '20px';
    host.style.top = 'auto';
    host.style.transform = 'translateX(-50%)';
  });

  // Dragging logic
  let isDragging = false;
  let dragOffsetX = 0;
  let dragOffsetY = 0;

  dragHandle.addEventListener('pointerdown', (e) => {
    isDragging = true;
    const rect = host.getBoundingClientRect();
    host.style.left = `${rect.left}px`;
    host.style.top = `${rect.top}px`;
    host.style.right = 'auto';
    host.style.bottom = 'auto';
    host.style.transform = 'none';

    dragOffsetX = e.clientX - rect.left;
    dragOffsetY = e.clientY - rect.top;
    dragHandle.setPointerCapture(e.pointerId);
  });

  dragHandle.addEventListener('pointermove', (e) => {
    if (!isDragging) return;
    const rect = host.getBoundingClientRect();
    const maxX = window.innerWidth - rect.width;
    const maxY = window.innerHeight - rect.height;
    const nextX = Math.max(0, Math.min(maxX, e.clientX - dragOffsetX));
    const nextY = Math.max(0, Math.min(maxY, e.clientY - dragOffsetY));
    host.style.left = `${nextX}px`;
    host.style.top = `${nextY}px`;
  });

  dragHandle.addEventListener('pointerup', (e) => {
    if (!isDragging) return;
    isDragging = false;
    try {
      dragHandle.releasePointerCapture(e.pointerId);
    } catch (_) {}
  });
})();
