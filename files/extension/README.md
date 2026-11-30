# Regain Clarity — Browser Extension (Manifest V3)

Lightweight, privacy-first Chrome/Edge extension that connects to the local Regain Clarity FastAPI backend (`http://localhost:8000/api`) to monitor visible feed content while explicitly enabled.

## Load in Chrome / Edge

1. Start the Regain Clarity backend (`http://localhost:8000`).
2. Open `chrome://extensions` (or `edge://extensions`).
3. Enable **Developer mode** (top-right).
4. Click **Load unpacked** and select this `extension/` folder.
5. Pin **Regain Clarity** to the toolbar and click its icon to open the popup.

## Privacy & Controls

- Monitoring is **Paused** by default and never activates silently.
- While paused or stopped, the content script does not read or transmit page text.
- Visible text is sent only to your configured local backend (`http://localhost:8000/api`) and is not stored in extension history.
