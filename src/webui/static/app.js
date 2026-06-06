// Minimal vanilla JS: dashboard polling + per-job SSE. No build step, no deps.

// Dashboard: refresh the job table periodically from a server-rendered partial.
function startDashboardPolling(el, url, intervalMs) {
  async function tick() {
    try {
      const res = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
      if (res.ok) el.innerHTML = await res.text();
    } catch (_) { /* transient; try again next tick */ }
  }
  setInterval(tick, intervalMs);
}

// Job detail: live progress (HTML fragment) + streaming log via Server-Sent Events.
function startJobStreams(jobId, progressUrl, logUrl) {
  const progressEl = document.getElementById("progress");
  const logEl = document.getElementById("log");

  if (progressEl) {
    const ps = new EventSource(progressUrl);
    ps.addEventListener("progress", (e) => { progressEl.innerHTML = e.data; });
    ps.addEventListener("done", () => { ps.close(); setTimeout(() => location.reload(), 600); });
    ps.onerror = () => { /* browser auto-reconnects */ };
  }

  if (logEl) {
    const ls = new EventSource(logUrl);
    const atBottom = () => logEl.scrollTop + logEl.clientHeight >= logEl.scrollHeight - 30;
    ls.addEventListener("logline", (e) => {
      const stick = atBottom();
      logEl.textContent += e.data + "\n";
      if (stick) logEl.scrollTop = logEl.scrollHeight;
    });
    ls.addEventListener("end", () => ls.close());
  }
}

window.AV1 = { startDashboardPolling, startJobStreams };
