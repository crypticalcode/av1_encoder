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

// File picker: browse server folders/videos and drop the chosen path into a field.
let _pickerTargetId = null;

async function _renderBrowse(path) {
  const res = await fetch("/api/browse" + (path ? "?path=" + encodeURIComponent(path) : ""));
  if (!res.ok) return;
  const data = await res.json();
  document.getElementById("browse-current").textContent = data.current;
  const list = document.getElementById("browse-list");
  list.innerHTML = "";

  if (data.parent) {
    const up = document.createElement("li");
    up.className = "browse-dir";
    up.textContent = "⬆ up one level";
    up.onclick = () => _renderBrowse(data.parent);
    list.appendChild(up);
  }
  if (data.entries.length === 0) {
    const empty = document.createElement("li");
    empty.className = "muted";
    empty.textContent = "(no folders or video files here)";
    list.appendChild(empty);
  }
  for (const entry of data.entries) {
    const li = document.createElement("li");
    if (entry.is_dir) {
      li.className = "browse-dir";
      li.textContent = "📁 " + entry.name;
      li.onclick = () => _renderBrowse(entry.path);
    } else {
      li.className = "browse-file";
      li.textContent = "🎬 " + entry.name;
      li.onclick = () => {
        if (_pickerTargetId) document.getElementById(_pickerTargetId).value = entry.path;
        closeFilePicker();
      };
    }
    list.appendChild(li);
  }
}

function openFilePicker(targetId) {
  _pickerTargetId = targetId;
  document.getElementById("browse-modal").hidden = false;
  const cur = document.getElementById(targetId).value;
  _renderBrowse(cur ? cur.replace(/[\\/][^\\/]*$/, "") : null);
}

function closeFilePicker() {
  document.getElementById("browse-modal").hidden = true;
}

window.AV1 = { startDashboardPolling, startJobStreams, openFilePicker, closeFilePicker };
