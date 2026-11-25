/**
 * Minimal Left Sidebar: Draggable Rhythm & Alarm Preset Palette.
 */

export function renderGuidePanel({ presets, settings, onQuickAddPreset }) {
  const list = document.getElementById('preset-list');
  list.innerHTML = '';

  presets.forEach((preset) => {
    const isAlarm = preset.mode === 'alarm';
    let splitText = preset.short_label;
    if (!isAlarm) {
      const effectiveBreak =
        preset.break_override_minutes !== null && preset.break_override_minutes !== undefined
          ? preset.break_override_minutes
          : settings.default_break_minutes;
      const effectiveWork = Math.max(1, preset.duration_minutes - effectiveBreak);
      splitText = `${effectiveWork}分專注 + ${effectiveBreak}分休息`;
    }

    const card = document.createElement('div');
    card.className =
      'preset-card rounded-xl p-2.5 bg-slate-900/90 border border-slate-800 hover:border-slate-600 space-y-1';
    card.draggable = true;
    card.style.borderLeft = `4px solid ${preset.color}`;

    card.innerHTML = `
      <div class="flex items-center justify-between gap-2">
        <div class="min-w-0">
          <div class="text-xs font-bold text-slate-100 truncate">${preset.name}</div>
          <div class="text-[11px] font-mono ${isAlarm ? 'text-rose-300' : 'text-sky-300'}">${splitText}</div>
        </div>
        <button type="button" class="btn-quick-add shrink-0 px-2 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-[11px] text-slate-200 transition">
          + 加入
        </button>
      </div>
      <p class="text-[11px] text-slate-400 leading-snug">${preset.summary}</p>
    `;

    card.addEventListener('dragstart', (e) => {
      window.__draggingPreset = preset;
      e.dataTransfer.setData('application/x-taskbreak-preset', JSON.stringify(preset));
      e.dataTransfer.effectAllowed = 'copy';
    });

    card.addEventListener('dragend', () => {
      window.__draggingPreset = null;
    });

    card.querySelector('.btn-quick-add').addEventListener('click', (e) => {
      e.stopPropagation();
      onQuickAddPreset(preset);
    });

    list.appendChild(card);
  });
}
