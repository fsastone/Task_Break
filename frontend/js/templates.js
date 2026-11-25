/**
 * Schedule Templates Modal controller.
 */
import { api, escapeHtml, minutesToHHMM, showToast } from './api.js';

export function initTemplatesModal({ getCurrentDate, onScheduleUpdated }) {
  const modal = document.getElementById('templates-modal');
  const listEl = document.getElementById('templates-list');
  const dateBadge = document.getElementById('tpl-current-date');
  const form = document.getElementById('save-template-form');
  const nameInput = document.getElementById('tpl-name');
  const descInput = document.getElementById('tpl-desc');

  async function refreshList() {
    dateBadge.textContent = getCurrentDate();
    const templates = await api.listTemplates();
    listEl.innerHTML = '';

    if (!templates.length) {
      listEl.innerHTML = '<div class="text-center text-slate-500 text-xs py-6">尚無儲存的排程模板</div>';
      return;
    }

    templates.forEach((tpl) => {
      const totalMinutes = tpl.blocks.reduce((acc, b) => acc + b.duration_minutes, 0);
      const hoursText = (totalMinutes / 60).toFixed(1).replace(/\.0$/, '');
      const card = document.createElement('div');
      card.className = 'p-3.5 rounded-xl bg-slate-900/90 border border-slate-800 space-y-2';

      const previewBlocks = tpl.blocks
        .slice(0, 4)
        .map(
          (b) =>
            `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-300">
              <span class="w-1.5 h-1.5 rounded-full" style="background:${escapeHtml(b.color)}"></span>
              ${minutesToHHMM(b.start_minute)} ${escapeHtml(b.title)} (${b.duration_minutes}m)
            </span>`
        )
        .join('');
      const moreCount = tpl.blocks.length > 4 ? `<span class="text-[10px] text-slate-500">+${tpl.blocks.length - 4} 個</span>` : '';

      card.innerHTML = `
        <div class="flex items-start justify-between gap-2">
          <div>
            <div class="text-sm font-bold text-slate-100">${escapeHtml(tpl.name)}</div>
            <div class="text-[11px] text-slate-400 mt-0.5">${escapeHtml(tpl.description || '無說明')}</div>
          </div>
          <div class="flex items-center gap-1.5 shrink-0">
            <button type="button" class="btn-apply px-3 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-semibold transition">
              套用至 ${getCurrentDate()}
            </button>
            <button type="button" class="btn-del px-2 py-1.5 rounded-lg bg-rose-600/20 hover:bg-rose-600/40 text-rose-300 text-xs transition" title="刪除模板">
              刪除
            </button>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-1.5 pt-1">
          <span class="text-[10px] px-2 py-0.5 rounded bg-violet-500/20 text-violet-300 font-mono">
            共 ${tpl.blocks.length} 區塊 · ${hoursText} 小時
          </span>
          ${previewBlocks}
          ${moreCount}
        </div>
      `;

      card.querySelector('.btn-apply').addEventListener('click', async () => {
        try {
          const schedule = await api.applyTemplate(tpl.id, {
            target_date: getCurrentDate(),
            replace_existing: true,
          });
          onScheduleUpdated(schedule);
          modal.classList.add('hidden');
          showToast(`已套用模板「${tpl.name}」至 ${getCurrentDate()}`, 'success');
        } catch (err) {
          showToast(err.message, 'error');
        }
      });

      card.querySelector('.btn-del').addEventListener('click', async () => {
        try {
          await api.deleteTemplate(tpl.id);
          showToast(`已刪除模板「${tpl.name}」`, 'info');
          await refreshList();
        } catch (err) {
          showToast(err.message, 'error');
        }
      });

      listEl.appendChild(card);
    });
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const name = nameInput.value.trim();
    if (!name) return;
    try {
      await api.createTemplateFromSchedule({
        name,
        description: descInput.value.trim(),
        tags: ['自訂'],
        source_date: getCurrentDate(),
      });
      nameInput.value = '';
      descInput.value = '';
      showToast(`已將 ${getCurrentDate()} 排程存為模板「${name}」`, 'success');
      await refreshList();
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  return {
    open: async () => {
      modal.classList.remove('hidden');
      await refreshList();
    },
  };
}
