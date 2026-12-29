/**
 * REST API client and shared formatting/toast utilities.
 */

export async function apiRequest(path, options = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let detail = `請求失敗 (${res.status})`;
    try {
      const err = await res.json();
      if (err.detail) detail = typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail);
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

export const api = {
  getPresets: () => apiRequest('/api/presets'),
  getSettings: () => apiRequest('/api/settings'),
  saveSettings: (payload) => apiRequest('/api/settings', { method: 'PUT', body: JSON.stringify(payload) }),

  getSchedule: (dateStr) => apiRequest(`/api/schedules/${dateStr}`),
  replaceSchedule: (dateStr, payload) =>
    apiRequest(`/api/schedules/${dateStr}`, { method: 'PUT', body: JSON.stringify(payload) }),
  addBlock: (dateStr, payload) =>
    apiRequest(`/api/schedules/${dateStr}/blocks`, { method: 'POST', body: JSON.stringify(payload) }),
  patchBlock: (dateStr, blockId, payload) =>
    apiRequest(`/api/schedules/${dateStr}/blocks/${blockId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  finishBlockEarly: (dateStr, blockId, pullBlockId = null) =>
    apiRequest(`/api/schedules/${dateStr}/blocks/${blockId}/finish-early`, {
      method: 'POST',
      body: JSON.stringify({ pull_block_id: pullBlockId }),
    }),
  deleteBlock: (dateStr, blockId) =>
    apiRequest(`/api/schedules/${dateStr}/blocks/${blockId}`, { method: 'DELETE' }),

  listTemplates: () => apiRequest('/api/templates'),
  createTemplateFromSchedule: (payload) =>
    apiRequest('/api/templates/from-schedule', { method: 'POST', body: JSON.stringify(payload) }),
  applyTemplate: (templateId, payload) =>
    apiRequest(`/api/templates/${templateId}/apply`, { method: 'POST', body: JSON.stringify(payload) }),
  deleteTemplate: (templateId) =>
    apiRequest(`/api/templates/${templateId}`, { method: 'DELETE' }),

  getRuntimeStatus: () => apiRequest('/api/runtime/status'),
  togglePauseToday: () => apiRequest('/api/runtime/pause-toggle', { method: 'POST' }),
  triggerManualBreak: (payload = {}) =>
    apiRequest('/api/runtime/manual-break', { method: 'POST', body: JSON.stringify(payload) }),
  cancelManualBreak: () => apiRequest('/api/runtime/cancel-break', { method: 'POST' }),
  testOverlay: () => apiRequest('/api/runtime/test-overlay', { method: 'POST' }),
};

export function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

export function minutesToHHMM(totalMinutes) {
  const clamped = Math.max(0, Math.min(1440, Math.round(totalMinutes)));
  const h = Math.floor(clamped / 60);
  const m = clamped % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function hhmmToMinutes(hhmm) {
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
}

export function formatSeconds(sec) {
  const s = Math.max(0, Math.floor(sec));
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export function todayDateStr() {
  const d = new Date();
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export function shiftDateStr(dateStr, deltaDays) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const dt = new Date(y, m - 1, d + deltaDays);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

export function clearToasts() {
  const container = document.getElementById('toast-container');
  if (container) container.innerHTML = '';
}

export function showToast(message, type = 'info', { undoAction = null, duration = 5000 } = {}) {
  const container = document.getElementById('toast-container');
  if (!container || container.classList.contains('hidden')) return;
  const colors = {
    info: 'bg-slate-800 border-slate-600 text-slate-100',
    success: 'bg-emerald-950/95 border-emerald-500/50 text-emerald-200',
    error: 'bg-rose-950/95 border-rose-500/50 text-rose-200',
  };
  const el = document.createElement('div');
  el.className = `pointer-events-auto px-3.5 py-2.5 rounded-lg border shadow-xl text-xs font-medium transition-opacity duration-300 flex items-center gap-3 ${colors[type] || colors.info}`;

  const textSpan = document.createElement('span');
  textSpan.textContent = message;
  el.appendChild(textSpan);

  let dismissed = false;
  const dismiss = () => {
    if (dismissed) return;
    dismissed = true;
    el.style.opacity = '0';
    setTimeout(() => el.remove(), 300);
  };

  if (typeof undoAction === 'function') {
    const undoBtn = document.createElement('button');
    undoBtn.type = 'button';
    undoBtn.textContent = '還原';
    undoBtn.className =
      'shrink-0 px-2.5 py-1 rounded bg-white/15 hover:bg-white/25 text-white font-semibold transition cursor-pointer';
    undoBtn.addEventListener('click', async () => {
      dismiss();
      await undoAction();
    });
    el.appendChild(undoBtn);
  }

  container.appendChild(el);
  setTimeout(dismiss, duration);
}
