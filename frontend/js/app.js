/**
 * Main Frontend Controller — 專注時鐘 · Task & Break
 * Today-only daily planning + Frameless Mini Mode + Method A & B Finish Early.
 */
import {
  api,
  clearToasts,
  formatSeconds,
  hhmmToMinutes,
  minutesToHHMM,
  showToast,
  todayDateStr,
} from './api.js';
import { renderGuidePanel } from './guide_panel.js';
import { initSettingsModal } from './settings_modal.js';
import { initTemplatesModal } from './templates.js';
import { TimelineController } from './timeline.js';

const state = {
  currentDate: todayDateStr(),
  settings: null,
  presets: [],
  schedule: null,
  runtime: null,
  isMiniMode: false,
};

const fullAppEl = document.getElementById('full-app');
const miniAppEl = document.getElementById('mini-app');
const sidebarEl = document.getElementById('left-sidebar');
const blockModal = document.getElementById('block-modal');
const blockForm = document.getElementById('block-form');
const pauseBtn = document.getElementById('btn-pause-today');

// --- Frameless Mini Window Mode & Native Drag ---
function updateMiniSizeButtons(activeSize) {
  miniAppEl.dataset.size = activeSize || 'md';
  document.querySelectorAll('.mini-size-btn').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.miniSize === activeSize);
  });
}

async function setMiniMode(enabled) {
  state.isMiniMode = enabled;
  fullAppEl.classList.toggle('hidden', enabled);
  miniAppEl.classList.toggle('hidden', !enabled);

  const toastContainer = document.getElementById('toast-container');
  if (enabled) {
    clearToasts();
  }
  if (toastContainer) {
    toastContainer.classList.toggle('hidden', enabled);
  }

  const size = state.settings?.mini_window_size || 'md';
  updateMiniSizeButtons(size);

  if (window.pywebview?.api?.set_mini_mode) {
    try {
      await window.pywebview.api.set_mini_mode(enabled, size);
    } catch (_) {}
  }
  if (!enabled) {
    renderAll();
  }
}

document.getElementById('btn-mini-mode').addEventListener('click', () => setMiniMode(true));
document.getElementById('btn-exit-mini').addEventListener('click', () => setMiniMode(false));

// Native DPI-exact Win32 drag for frameless mini window
function bindMiniDrag(el) {
  el.addEventListener('pointerdown', async (e) => {
    if (e.button !== 0 || e.target.closest('button')) return;
    if (!window.pywebview?.api?.begin_drag) return;
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    await window.pywebview.api.begin_drag();

    let busy = false;
    const onMove = () => {
      if (busy) return;
      busy = true;
      window.pywebview.api.update_drag().finally(() => {
        busy = false;
      });
    };

    const onUp = () => {
      el.removeEventListener('pointermove', onMove);
      el.removeEventListener('pointerup', onUp);
      el.removeEventListener('pointercancel', onUp);
      if (el.hasPointerCapture(e.pointerId)) {
        el.releasePointerCapture(e.pointerId);
      }
      window.pywebview.api.end_drag();
    };

    el.addEventListener('pointermove', onMove);
    el.addEventListener('pointerup', onUp);
    el.addEventListener('pointercancel', onUp);
  });
}
bindMiniDrag(document.getElementById('mini-drag-bar'));
bindMiniDrag(document.getElementById('mini-center-drag'));

document.querySelectorAll('.mini-size-btn').forEach((btn) => {
  btn.addEventListener('click', async () => {
    const newSize = btn.dataset.miniSize;
    updateMiniSizeButtons(newSize);
    if (window.pywebview?.api?.resize_mini) {
      try {
        await window.pywebview.api.resize_mini(newSize);
      } catch (_) {}
    }
    if (state.settings && state.settings.mini_window_size !== newSize) {
      try {
        state.settings = await api.saveSettings({
          ...state.settings,
          mini_window_size: newSize,
        });
      } catch (_) {}
    }
  });
});

// --- Block Editor Modal Helpers ---
function updateBlockSplitPreview() {
  const mode = document.getElementById('bf-mode').value;
  const breakSection = document.getElementById('bf-break-section');
  const isAlarm = mode === 'alarm';
  breakSection.classList.toggle('hidden', isAlarm);
  if (isAlarm) return;

  const duration = Math.max(1, Number(document.getElementById('bf-duration').value) || 60);
  const modeRadio = document.querySelector('input[name="bf-break-mode"]:checked').value;
  const overrideWrap = document.getElementById('bf-override-wrap');
  const globalBreak = state.settings?.default_break_minutes ?? 5;

  document.getElementById('bf-global-val').textContent = String(globalBreak);

  let effectiveBreak;
  if (modeRadio === 'override') {
    overrideWrap.classList.remove('hidden');
    const overrideVal = Math.max(0, Number(document.getElementById('bf-override-min').value) || 0);
    effectiveBreak = Math.min(overrideVal, duration - 1);
  } else {
    overrideWrap.classList.add('hidden');
    effectiveBreak = Math.min(globalBreak, duration - 1);
  }
  const effectiveWork = Math.max(1, duration - effectiveBreak);
  document.getElementById('bf-split-preview').textContent =
    `${effectiveWork} 分工作 + ${effectiveBreak} 分休息`;
}

function openBlockModal(block = null, prefill = {}) {
  const isEdit = Boolean(block);
  document.getElementById('block-modal-title').textContent = isEdit ? '編輯區塊' : '新增區塊';
  document.getElementById('bf-id').value = isEdit ? block.id : '';
  document.getElementById('bf-title').value = isEdit ? block.title : prefill.title || '';
  document.getElementById('bf-mode').value = isEdit ? block.mode : prefill.mode || 'flow';
  document.getElementById('bf-color').value = isEdit ? block.color : prefill.color || '#3B82F6';
  document.getElementById('bf-start').value = minutesToHHMM(
    isEdit ? block.start_minute : prefill.start_minute ?? 9 * 60
  );
  document.getElementById('bf-duration').value = isEdit ? block.duration_minutes : prefill.duration_minutes ?? 60;
  document.getElementById('bf-notes').value = isEdit ? block.notes || '' : '';

  const overrideVal = isEdit ? block.break_override_minutes : prefill.break_override_minutes ?? null;
  if (overrideVal !== null && overrideVal !== undefined && document.getElementById('bf-mode').value !== 'alarm') {
    document.querySelector('input[name="bf-break-mode"][value="override"]').checked = true;
    document.getElementById('bf-override-min').value = overrideVal;
  } else {
    document.querySelector('input[name="bf-break-mode"][value="global"]').checked = true;
    document.getElementById('bf-override-min').value = 1;
  }

  document.getElementById('bf-delete').classList.toggle('hidden', !isEdit);
  updateBlockSplitPreview();
  blockModal.classList.remove('hidden');
  document.getElementById('bf-title').focus();
}

// --- Render Views ---
function getActiveWorkingBlockId() {
  if (state.runtime?.phase === 'working' && state.runtime.active_block) {
    return state.runtime.active_block.id;
  }
  return null;
}

function renderAll() {
  document.getElementById('today-label').textContent = state.currentDate;
  document.getElementById('snap-badge').textContent = `${state.settings.timeline_step_minutes} 分鐘`;

  const blocks = state.schedule.blocks || [];
  const focusBlocks = blocks.filter((b) => b.mode !== 'alarm');
  const totalWork = focusBlocks.reduce((acc, b) => acc + b.resolved.effective_work_minutes, 0);
  const totalBreak = focusBlocks.reduce((acc, b) => acc + b.resolved.effective_break_minutes, 0);

  document.getElementById('sum-blocks').textContent = String(blocks.length);
  document.getElementById('sum-work').textContent =
    totalWork >= 60 ? `${Math.floor(totalWork / 60)}h ${totalWork % 60}m` : `${totalWork}m`;
  document.getElementById('sum-break').textContent = `${totalBreak}m`;

  renderGuidePanel({
    presets: state.presets,
    settings: state.settings,
    onQuickAddPreset: handleQuickAddPreset,
  });

  timeline.render(state.schedule, state.settings, getActiveWorkingBlockId());
}

async function loadTodaySchedule(scrollAfter = false) {
  state.currentDate = todayDateStr();
  state.schedule = await api.getSchedule(state.currentDate);
  renderAll();
  if (scrollAfter) timeline.scrollToNowOrMorning();
}

function findNextFreeMinute(duration) {
  const blocks = state.schedule?.blocks || [];
  if (!blocks.length) {
    const now = new Date();
    const snapped = Math.ceil((now.getHours() * 60 + now.getMinutes()) / 5) * 5;
    return Math.min(1440 - duration, Math.max(9 * 60, snapped));
  }
  const last = blocks[blocks.length - 1];
  return Math.min(1440 - duration, last.start_minute + last.duration_minutes);
}

async function handleQuickAddPreset(preset) {
  const startMin = findNextFreeMinute(preset.duration_minutes);
  if (preset.mode === 'alarm') {
    openBlockModal(null, {
      title: '定時提醒',
      mode: 'alarm',
      color: preset.color,
      start_minute: startMin,
      duration_minutes: preset.duration_minutes,
    });
    return;
  }
  await createBlockFromPreset(preset, startMin);
}

// --- Undo Snapshot Helper ---
function captureScheduleSnapshot() {
  if (!state.schedule) return null;
  return {
    date: state.schedule.date,
    applied_template_id: state.schedule.applied_template_id ?? null,
    is_paused_today: Boolean(state.schedule.is_paused_today),
    blocks: (state.schedule.blocks || []).map(({ resolved, ...raw }) => ({ ...raw })),
  };
}

function makeUndoAction(snapshot) {
  if (!snapshot) return null;
  return async () => {
    try {
      state.schedule = await api.replaceSchedule(snapshot.date, snapshot);
      await pollRuntimeStatus();
      renderAll();
      showToast('已還原至上一個狀態', 'info');
    } catch (err) {
      showToast(`還原失敗：${err.message}`, 'error');
    }
  };
}

async function createBlockFromPreset(preset, startMin) {
  const clampedStart = Math.max(0, Math.min(1440 - preset.duration_minutes, startMin));
  if (preset.mode === 'alarm') {
    openBlockModal(null, {
      title: '定時提醒',
      mode: 'alarm',
      color: preset.color,
      start_minute: clampedStart,
      duration_minutes: preset.duration_minutes,
    });
    return;
  }
  const snap = captureScheduleSnapshot();
  try {
    state.schedule = await api.addBlock(state.currentDate, {
      title: preset.name,
      mode: preset.mode,
      color: preset.color,
      start_minute: clampedStart,
      duration_minutes: preset.duration_minutes,
      break_override_minutes: preset.break_override_minutes,
      notes: '',
    });
    renderAll();
    showToast(`已新增「${preset.name}」於 ${minutesToHHMM(clampedStart)}`, 'success', {
      undoAction: makeUndoAction(snap),
    });
  } catch (err) {
    showToast(err.message, 'error');
  }
}

// --- Method B & Method A Handlers ---
async function handleFinishEarly(activeBlock) {
  const snap = captureScheduleSnapshot();
  try {
    state.schedule = await api.finishBlockEarly(state.currentDate, activeBlock.id, null);
    await pollRuntimeStatus();
    renderAll();
    showToast(`「${activeBlock.title}」提前完成，已進入休息`, 'success', {
      undoAction: makeUndoAction(snap),
    });
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function handlePullOverActive(activeBlock, pulledBlock) {
  const snap = captureScheduleSnapshot();
  try {
    state.schedule = await api.finishBlockEarly(state.currentDate, activeBlock.id, pulledBlock.id);
    await pollRuntimeStatus();
    renderAll();
    showToast(`「${activeBlock.title}」進入休息，「${pulledBlock.title}」已接續`, 'success', {
      undoAction: makeUndoAction(snap),
    });
  } catch (err) {
    renderAll();
    showToast(err.message, 'error');
  }
}

// --- Timeline Controller ---
const timeline = new TimelineController({
  onDropPreset: createBlockFromPreset,
  onMoveBlock: async (blk, newStartMin) => {
    const snap = captureScheduleSnapshot();
    try {
      state.schedule = await api.patchBlock(state.currentDate, blk.id, {
        start_minute: newStartMin,
      });
      renderAll();
      showToast(`已移動至 ${minutesToHHMM(newStartMin)}`, 'info', {
        undoAction: makeUndoAction(snap),
      });
    } catch (err) {
      renderAll();
      showToast(err.message, 'error');
    }
  },
  onResizeBlock: async (blk, newDuration) => {
    const snap = captureScheduleSnapshot();
    try {
      const payload = { duration_minutes: newDuration };
      if (blk.mode !== 'alarm' && blk.break_override_minutes !== null && blk.break_override_minutes >= newDuration) {
        payload.break_override_minutes = Math.max(0, newDuration - 1);
      }
      state.schedule = await api.patchBlock(state.currentDate, blk.id, payload);
      renderAll();
      showToast(`已調整時長為 ${newDuration} 分鐘`, 'info', {
        undoAction: makeUndoAction(snap),
      });
    } catch (err) {
      renderAll();
      showToast(err.message, 'error');
    }
  },
  onClickBlock: (blk) => openBlockModal(blk),
  onDoubleClickEmpty: (startMin) =>
    openBlockModal(null, { start_minute: startMin, duration_minutes: 60, mode: 'flow', color: '#3B82F6' }),
  onFinishEarly: handleFinishEarly,
  onPullOverActive: handlePullOverActive,
});

// --- Runtime Status Poller ---
async function pollRuntimeStatus() {
  try {
    const today = todayDateStr();
    if (today !== state.currentDate) {
      await loadTodaySchedule(true);
    }

    const rt = await api.getRuntimeStatus();
    state.runtime = rt;

    // Keep timeline active-block highlight & "任務提前完成" button synced
    timeline.setActiveWorkingBlock(getActiveWorkingBlockId());

    const dot = document.getElementById('runtime-dot');
    const label = document.getElementById('runtime-label');
    const timer = document.getElementById('runtime-timer');

    const mDot = document.getElementById('mini-dot');
    const mPhase = document.getElementById('mini-phase');
    const mTimer = document.getElementById('mini-timer');
    const mTitle = document.getElementById('mini-title');
    const mProgress = document.getElementById('mini-progress');
    const mFinishBtn = document.getElementById('mini-btn-finish-early');
    const mPauseBtn = document.getElementById('mini-btn-pause');

    const pauseText = rt.is_paused_today ? '恢復提醒' : '暫停提醒';
    pauseBtn.textContent = rt.is_paused_today ? '恢復今日提醒' : '暫停今日提醒';
    pauseBtn.classList.toggle('bg-amber-600/80', rt.is_paused_today);
    pauseBtn.classList.toggle('bg-slate-800', !rt.is_paused_today);
    mPauseBtn.textContent = pauseText;

    // Only show "任務提前完成" in mini mode when currently working on a block
    mFinishBtn.classList.toggle('hidden', rt.phase !== 'working');

    const pct =
      rt.total_phase_seconds > 0
        ? Math.max(0, Math.min(100, (rt.remaining_seconds / rt.total_phase_seconds) * 100))
        : 0;
    mProgress.style.width = `${pct}%`;

    if (rt.phase === 'working' && rt.active_block) {
      dot.className = 'w-2.5 h-2.5 rounded-full bg-sky-400 animate-pulse shrink-0';
      label.textContent = `專注中：${rt.active_block.title}`;
      timer.textContent = formatSeconds(rt.remaining_seconds);
      timer.classList.remove('hidden');

      mDot.className = 'w-2 h-2 rounded-full bg-sky-400 animate-pulse shrink-0';
      mPhase.textContent = '專注中';
      mTimer.textContent = formatSeconds(rt.remaining_seconds);
      mTimer.className = 'font-mono font-bold tracking-tight text-sky-300 leading-none';
      mTitle.textContent = rt.active_block.title;
      mProgress.className = 'h-full bg-sky-400 transition-all duration-500';
    } else if (rt.phase === 'breaking' || rt.phase === 'manual_break') {
      dot.className = 'w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse shrink-0';
      label.textContent = '休息中';
      timer.textContent = formatSeconds(rt.remaining_seconds);
      timer.classList.remove('hidden');

      mDot.className = 'w-2 h-2 rounded-full bg-emerald-400 animate-pulse shrink-0';
      mPhase.textContent = '休息中';
      mTimer.textContent = formatSeconds(rt.remaining_seconds);
      mTimer.className = 'font-mono font-bold tracking-tight text-emerald-300 leading-none';
      mTitle.textContent = rt.message || '切換任務與休息';
      mProgress.className = 'h-full bg-emerald-400 transition-all duration-500';
    } else if (rt.phase === 'alarm' && rt.active_block) {
      dot.className = 'w-2.5 h-2.5 rounded-full bg-rose-400 animate-pulse shrink-0';
      label.textContent = `⏰ ${rt.active_block.title}`;
      timer.textContent = formatSeconds(rt.remaining_seconds);
      timer.classList.remove('hidden');

      mDot.className = 'w-2 h-2 rounded-full bg-rose-400 animate-pulse shrink-0';
      mPhase.textContent = '⏰ 鬧鐘提醒';
      mTimer.textContent = formatSeconds(rt.remaining_seconds);
      mTimer.className = 'font-mono font-bold tracking-tight text-rose-300 leading-none';
      mTitle.textContent = rt.message || rt.active_block.title;
      mProgress.className = 'h-full bg-rose-400 transition-all duration-500';
    } else if (rt.phase === 'paused') {
      dot.className = 'w-2.5 h-2.5 rounded-full bg-amber-400 shrink-0';
      label.textContent = '今日提醒已暫停';
      timer.classList.add('hidden');

      mDot.className = 'w-2 h-2 rounded-full bg-amber-400 shrink-0';
      mPhase.textContent = '已暫停';
      mTimer.textContent = 'PAUSED';
      mTimer.className = 'font-mono font-bold tracking-tight text-amber-300 leading-none mini-timer-paused';
      mTitle.textContent = '今日提醒已暫停';
    } else {
      dot.className = 'w-2.5 h-2.5 rounded-full bg-slate-500 shrink-0';
      label.textContent = rt.next_block
        ? `下一個：${minutesToHHMM(rt.next_block.start_minute)} ${rt.next_block.title}`
        : '待命中';
      timer.classList.add('hidden');

      mDot.className = 'w-2 h-2 rounded-full bg-slate-500 shrink-0';
      mPhase.textContent = '待命中';
      mTimer.textContent = '--:--';
      mTimer.className = 'font-mono font-bold tracking-tight text-slate-400 leading-none';
      mTitle.textContent = rt.next_block
        ? `下一個 ${minutesToHHMM(rt.next_block.start_minute)} ${rt.next_block.title}`
        : '今日無後續排程';
    }
  } catch (_) {}
}

// --- Wire Modals & Event Listeners ---
const templatesModal = initTemplatesModal({
  getCurrentDate: () => state.currentDate,
  onScheduleUpdated: (sched) => {
    state.schedule = sched;
    renderAll();
  },
});

const settingsModal = initSettingsModal({
  getSettings: () => state.settings,
  onSettingsSaved: async (saved) => {
    state.settings = saved;
    state.schedule = await api.getSchedule(state.currentDate);
    renderAll();
  },
});

document.getElementById('btn-toggle-sidebar').addEventListener('click', () => {
  sidebarEl.classList.toggle('collapsed');
});

document.getElementById('btn-add-custom').addEventListener('click', () => {
  openBlockModal(null, { start_minute: findNextFreeMinute(60), duration_minutes: 60 });
});

document.getElementById('btn-scroll-now').addEventListener('click', () => timeline.scrollToNowOrMorning());
document.getElementById('btn-open-templates').addEventListener('click', () => templatesModal.open());
document.getElementById('btn-open-settings').addEventListener('click', () => settingsModal.open());

document.getElementById('mini-btn-finish-early').addEventListener('click', () => {
  if (state.runtime?.phase === 'working' && state.runtime.active_block) {
    handleFinishEarly(state.runtime.active_block);
  }
});

async function togglePauseAction() {
  try {
    const res = await api.togglePauseToday();
    await pollRuntimeStatus();
    showToast(res.is_paused_today ? '已暫停今日提醒' : '已恢復今日提醒', 'info');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

pauseBtn.addEventListener('click', togglePauseAction);
document.getElementById('mini-btn-pause').addEventListener('click', togglePauseAction);

// Block Editor listeners
document.getElementById('bf-mode').addEventListener('change', (e) => {
  if (e.target.value === 'alarm') {
    document.getElementById('bf-duration').value = 5;
    document.getElementById('bf-color').value = '#F43F5E';
  }
  updateBlockSplitPreview();
});
document.querySelectorAll('input[name="bf-break-mode"]').forEach((r) =>
  r.addEventListener('change', updateBlockSplitPreview)
);
document.getElementById('bf-duration').addEventListener('input', updateBlockSplitPreview);
document.getElementById('bf-override-min').addEventListener('input', updateBlockSplitPreview);
document.querySelectorAll('[data-swatch]').forEach((btn) =>
  btn.addEventListener('click', () => {
    document.getElementById('bf-color').value = btn.dataset.swatch;
  })
);

blockForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const id = document.getElementById('bf-id').value;
  const mode = document.getElementById('bf-mode').value;
  const isAlarm = mode === 'alarm';
  const breakMode = document.querySelector('input[name="bf-break-mode"]:checked').value;
  const breakOverride = isAlarm
    ? 0
    : breakMode === 'override'
      ? Number(document.getElementById('bf-override-min').value)
      : null;

  const basePayload = {
    title: document.getElementById('bf-title').value.trim(),
    mode,
    color: document.getElementById('bf-color').value,
    start_minute: hhmmToMinutes(document.getElementById('bf-start').value),
    duration_minutes: Number(document.getElementById('bf-duration').value),
    break_override_minutes: breakOverride,
    notes: document.getElementById('bf-notes').value.trim(),
  };

  const snap = captureScheduleSnapshot();
  try {
    if (id) {
      state.schedule = await api.patchBlock(state.currentDate, id, {
        ...basePayload,
        clear_break_override: !isAlarm && breakOverride === null,
      });
      showToast('已更新區塊', 'success', { undoAction: makeUndoAction(snap) });
    } else {
      state.schedule = await api.addBlock(state.currentDate, basePayload);
      showToast('已新增區塊', 'success', { undoAction: makeUndoAction(snap) });
    }
    blockModal.classList.add('hidden');
    renderAll();
  } catch (err) {
    showToast(err.message, 'error');
  }
});

document.getElementById('bf-delete').addEventListener('click', async () => {
  const id = document.getElementById('bf-id').value;
  if (!id) return;
  const snap = captureScheduleSnapshot();
  try {
    state.schedule = await api.deleteBlock(state.currentDate, id);
    blockModal.classList.add('hidden');
    renderAll();
    showToast('已刪除區塊', 'info', { undoAction: makeUndoAction(snap) });
  } catch (err) {
    showToast(err.message, 'error');
  }
});

document.querySelectorAll('[data-close-modal]').forEach((btn) =>
  btn.addEventListener('click', () => {
    document.getElementById(btn.dataset.closeModal).classList.add('hidden');
  })
);
document.querySelectorAll('.modal-backdrop').forEach((backdrop) =>
  backdrop.addEventListener('click', (e) => {
    if (e.target === backdrop) backdrop.classList.add('hidden');
  })
);
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    document.querySelectorAll('.modal-backdrop').forEach((m) => m.classList.add('hidden'));
  }
});

async function bootstrap() {
  try {
    const [settings, presetData] = await Promise.all([api.getSettings(), api.getPresets()]);
    state.settings = settings;
    state.presets = presetData.presets;
    await loadTodaySchedule(true);
    await pollRuntimeStatus();

    if (new URLSearchParams(window.location.search).get('mini') === '1') {
      await setMiniMode(true);
    }

    setInterval(pollRuntimeStatus, 1000);
    setInterval(() => timeline.updateNowIndicator(), 15000);
  } catch (err) {
    showToast(`初始化失敗：${err.message}`, 'error');
  }
}

bootstrap();
