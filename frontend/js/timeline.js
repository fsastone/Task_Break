/**
 * Interactive Single-Day Calendar Timeline (Today-only focus).
 * Supports Method B ("任務提前完成" button on active working block)
 * and Method A (drag another non-alarm block onto active working block to pull it forward).
 */
import { escapeHtml, minutesToHHMM } from './api.js';

export const PX_PER_MIN = 3.0; // Zoomed daytime scale: 1 hour = 180px, 15 min = 45px, 5 min = 15px
const MIN_BLOCK_HEIGHT_PX = 15 * PX_PER_MIN; // 15-minute minimum visual height (45px) for work blocks
const MIN_ALARM_HEIGHT_PX = 24;              // Crisp single-line pill height for 5m alarms (sits on top via z-index)

export class TimelineController {
  constructor({
    onDropPreset,
    onMoveBlock,
    onResizeBlock,
    onClickBlock,
    onDoubleClickEmpty,
    onFinishEarly,
    onPullOverActive,
  }) {
    this.onDropPreset = onDropPreset;
    this.onMoveBlock = onMoveBlock;
    this.onResizeBlock = onResizeBlock;
    this.onClickBlock = onClickBlock;
    this.onDoubleClickEmpty = onDoubleClickEmpty;
    this.onFinishEarly = onFinishEarly;
    this.onPullOverActive = onPullOverActive;

    this.scrollEl = document.getElementById('timeline-scroll');
    this.wrapperEl = document.getElementById('timeline-wrapper');
    this.gutterEl = document.getElementById('timeline-gutter');
    this.trackEl = document.getElementById('timeline-track');
    this.gridEl = document.getElementById('timeline-grid');
    this.nowEl = document.getElementById('now-indicator');
    this.ghostEl = document.getElementById('drag-ghost');
    this.blocksLayerEl = document.getElementById('blocks-layer');

    this.settings = null;
    this.schedule = null;
    this.activeWorkingBlockId = null;

    this._bindTrackEvents();
  }

  get dayStartMin() {
    return (this.settings?.day_start_hour ?? 6) * 60;
  }

  get dayEndMin() {
    return (this.settings?.day_end_hour ?? 24) * 60;
  }

  get stepMin() {
    return this.settings?.timeline_step_minutes ?? 5;
  }

  minuteToY(minute) {
    return (minute - this.dayStartMin) * PX_PER_MIN;
  }

  yToSnappedMinute(y) {
    const rawMin = this.dayStartMin + y / PX_PER_MIN;
    const snapped = Math.round(rawMin / this.stepMin) * this.stepMin;
    return Math.max(this.dayStartMin, Math.min(this.dayEndMin - 1, snapped));
  }

  setActiveWorkingBlock(blockId) {
    if (this.activeWorkingBlockId !== blockId) {
      this.activeWorkingBlockId = blockId;
      if (this.schedule && this.settings) {
        this._renderBlocks();
      }
    }
  }

  render(schedule, settings, activeWorkingBlockId = this.activeWorkingBlockId) {
    this.schedule = schedule;
    this.settings = settings;
    this.activeWorkingBlockId = activeWorkingBlockId;

    const totalMinutes = this.dayEndMin - this.dayStartMin;
    this.wrapperEl.style.height = `${totalMinutes * PX_PER_MIN}px`;

    this._renderGrid();
    this.updateNowIndicator();
    this._renderBlocks();
  }

  scrollToNowOrMorning() {
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    const targetMin =
      nowMin >= this.dayStartMin && nowMin <= this.dayEndMin
        ? Math.max(this.dayStartMin, nowMin - 90)
        : Math.max(this.dayStartMin, 8 * 60 + 30);
    this.scrollEl.scrollTop = this.minuteToY(targetMin);
  }

  updateNowIndicator() {
    if (!this.settings) return;
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes() + now.getSeconds() / 60;
    if (nowMin < this.dayStartMin || nowMin > this.dayEndMin) {
      this.nowEl.classList.add('hidden');
      return;
    }
    this.nowEl.style.top = `${this.minuteToY(nowMin)}px`;
    this.nowEl.classList.remove('hidden');
  }

  _renderGrid() {
    this.gutterEl.innerHTML = '';
    this.gridEl.innerHTML = '';

    for (let h = this.settings.day_start_hour; h <= this.settings.day_end_hour; h++) {
      const y = this.minuteToY(h * 60);
      if (h < this.settings.day_end_hour) {
        const row = document.createElement('div');
        row.className = 'timeline-hour-row';
        row.style.top = `${y}px`;
        this.gridEl.appendChild(row);

        const half = document.createElement('div');
        half.className = 'timeline-half-row';
        half.style.top = `${y + 30 * PX_PER_MIN}px`;
        this.gridEl.appendChild(half);
      }
      if (h > this.settings.day_start_hour && h < this.settings.day_end_hour) {
        const label = document.createElement('div');
        label.className = 'timeline-gutter-label';
        label.style.top = `${y}px`;
        label.textContent = `${String(h).padStart(2, '0')}:00`;
        this.gutterEl.appendChild(label);
      }
    }
  }

  _renderBlocks() {
    this.blocksLayerEl.innerHTML = '';
    if (!this.schedule) return;
    this.schedule.blocks.forEach((blk) => {
      this.blocksLayerEl.appendChild(this._createBlockElement(blk));
    });
  }

  _getActiveWorkingBlock() {
    if (!this.activeWorkingBlockId || !this.schedule) return null;
    return this.schedule.blocks.find((b) => b.id === this.activeWorkingBlockId) || null;
  }

  _createBlockElement(blk) {
    const { resolved } = blk;
    const isAlarm = resolved.is_alarm || blk.mode === 'alarm';
    const isActiveWorking = !isAlarm && blk.id === this.activeWorkingBlockId;

    const topY = this.minuteToY(blk.start_minute);
    const minH = isAlarm ? MIN_ALARM_HEIGHT_PX : MIN_BLOCK_HEIGHT_PX;
    const totalH = Math.max(minH, blk.duration_minutes * PX_PER_MIN);
    const breakRatio = isAlarm ? 0 : resolved.effective_break_minutes / blk.duration_minutes;
    const breakH =
      !isAlarm && resolved.effective_break_minutes > 0
        ? Math.max(18, Math.round(totalH * breakRatio))
        : 0;
    const workH = Math.max(18, totalH - breakH);

    const card = document.createElement('div');
    card.className = `time-block${isActiveWorking ? ' ring-2 ring-sky-300/80' : ''}`;
    card.dataset.blockId = blk.id;
    card.style.top = `${topY}px`;
    card.style.height = `${totalH}px`;
    card.style.zIndex = isAlarm ? '14' : (blk.duration_minutes <= 15 ? '10' : '5');
    card.style.backgroundColor = `${blk.color}CC`;
    card.style.borderLeft = `4px solid ${blk.color}`;

    const timeRange = `${minutesToHHMM(blk.start_minute)} – ${minutesToHHMM(resolved.end_minute)}`;

    const safeTitle = escapeHtml(blk.title);
    const safeNotes = escapeHtml(blk.notes);

    if (isAlarm) {
      card.innerHTML = `
        <div class="time-block-work justify-center" style="height:${totalH}px">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold text-white truncate">⏰ ${safeTitle}${safeNotes ? ` · ${safeNotes}` : ''}</span>
            <span class="text-[10px] font-mono text-white/90 shrink-0">${timeRange}</span>
          </div>
        </div>
        <div class="time-block-resize" title="拉動調整時長"></div>
      `;
    } else {
      const finishBtnHtml = isActiveWorking
        ? `<button type="button" class="btn-finish-early shrink-0 px-2 py-0.5 rounded bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-[11px] font-bold shadow transition" title="提前結束專注，立刻開始休息並自動前移後續區塊">
             ✓ 任務提前完成
           </button>`
        : '';

      card.innerHTML = `
        <div class="time-block-work" style="height:${workH}px">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs font-bold text-white truncate">${safeTitle}</span>
            <div class="flex items-center gap-1.5 shrink-0">
              ${finishBtnHtml}
              <span class="text-[10px] font-mono text-white/90">${timeRange}</span>
            </div>
          </div>
          ${
            workH >= 42
              ? `<div class="mt-0.5 text-[11px] font-mono text-white/85 truncate">
                  ${resolved.effective_work_minutes}分專注 + ${resolved.effective_break_minutes}分休息
                </div>`
              : ''
          }
          ${
            workH >= 66 && safeNotes
              ? `<div class="mt-0.5 text-[10px] text-white/80 truncate">${safeNotes}</div>`
              : ''
          }
        </div>
        ${
          breakH > 0
            ? `<div class="time-block-break" style="height:${breakH}px">
                <span class="truncate">休息 ${resolved.effective_break_minutes} 分鐘</span>
              </div>`
            : ''
        }
        <div class="time-block-resize" title="拉動調整總時長"></div>
      `;
    }

    const finishBtn = card.querySelector('.btn-finish-early');
    if (finishBtn) {
      finishBtn.addEventListener('pointerdown', (e) => e.stopPropagation());
      finishBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this.onFinishEarly(blk);
      });
    }

    this._attachPointerHandlers(card, blk);
    return card;
  }

  _attachPointerHandlers(card, blk) {
    const resizeHandle = card.querySelector('.time-block-resize');

    resizeHandle.addEventListener('pointerdown', (e) => {
      e.stopPropagation();
      e.preventDefault();
      const startY = e.clientY;
      const origDuration = blk.duration_minutes;
      let latestDuration = origDuration;
      card.classList.add('dragging');

      const onMove = (ev) => {
        const deltaMin = (ev.clientY - startY) / PX_PER_MIN;
        const snapped = Math.round((origDuration + deltaMin) / this.stepMin) * this.stepMin;
        const maxAllowed = Math.min(240, 1440 - blk.start_minute);
        latestDuration = Math.max(this.stepMin, Math.min(maxAllowed, snapped));
        card.style.height = `${Math.max(24, latestDuration * PX_PER_MIN)}px`;
      };

      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        card.classList.remove('dragging');
        if (latestDuration !== origDuration) {
          this.onResizeBlock(blk, latestDuration);
        }
      };

      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    });

    card.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      e.preventDefault();
      const startY = e.clientY;
      const origStartMin = blk.start_minute;
      let moved = false;
      let latestStartMin = origStartMin;
      let hoveringActive = false;

      const activeBlock = this._getActiveWorkingBlock();
      const canPullOverActive =
        activeBlock && blk.id !== activeBlock.id && blk.mode !== 'alarm';
      const activeEl = canPullOverActive
        ? this.blocksLayerEl.querySelector(`[data-block-id="${activeBlock.id}"]`)
        : null;

      const onMove = (ev) => {
        if (!moved && Math.abs(ev.clientY - startY) < 5) return;
        moved = true;
        card.classList.add('dragging');
        const deltaMin = (ev.clientY - startY) / PX_PER_MIN;
        const snapped = Math.round((origStartMin + deltaMin) / this.stepMin) * this.stepMin;
        latestStartMin = Math.max(0, Math.min(1440 - blk.duration_minutes, snapped));
        card.style.top = `${this.minuteToY(latestStartMin)}px`;

        if (canPullOverActive) {
          const dragEnd = latestStartMin + blk.duration_minutes;
          const actStart = activeBlock.start_minute;
          const actEnd = activeBlock.resolved.end_minute;
          hoveringActive = latestStartMin < actEnd && dragEnd > actStart;
          if (activeEl) {
            activeEl.classList.toggle('ring-emerald-400', hoveringActive);
            activeEl.classList.toggle('ring-sky-300/80', !hoveringActive);
          }
        }
      };

      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        card.classList.remove('dragging');
        if (activeEl) {
          activeEl.classList.remove('ring-emerald-400');
          activeEl.classList.add('ring-sky-300/80');
        }
        if (!moved) {
          this.onClickBlock(blk);
        } else if (hoveringActive && canPullOverActive) {
          // Method A: dropped onto active working block -> finish active early & pull this block right after break
          this.onPullOverActive(activeBlock, blk);
        } else if (latestStartMin !== origStartMin) {
          this.onMoveBlock(blk, latestStartMin);
        }
      };

      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
    });
  }

  _bindTrackEvents() {
    // Drag-and-drop from left preset palette (WYSIWYG ghost height matching duration)
    this.trackEl.addEventListener('dragover', (e) => {
      if (!e.dataTransfer.types.includes('application/x-taskbreak-preset')) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';

      const rect = this.trackEl.getBoundingClientRect();
      const y = e.clientY - rect.top;
      const preset = window.__draggingPreset;
      const dur = preset?.duration_minutes ?? 60;
      const startMin = Math.min(1440 - dur, this.yToSnappedMinute(y));
      this.ghostEl.style.top = `${this.minuteToY(startMin)}px`;
      this.ghostEl.style.height = `${Math.max(24, dur * PX_PER_MIN)}px`;
      if (preset?.color) {
        this.ghostEl.style.borderColor = preset.color;
        this.ghostEl.style.backgroundColor = `${preset.color}2A`;
      }
      this.ghostEl.textContent = `${preset?.name || '新區塊'} · ${minutesToHHMM(startMin)} – ${minutesToHHMM(startMin + dur)} (${dur}分)`;
      this.ghostEl.classList.remove('hidden');
    });

    this.trackEl.addEventListener('dragleave', (e) => {
      if (!this.trackEl.contains(e.relatedTarget)) {
        this.ghostEl.classList.add('hidden');
      }
    });

    this.trackEl.addEventListener('drop', (e) => {
      this.ghostEl.classList.add('hidden');
      window.__draggingPreset = null;
      const raw = e.dataTransfer.getData('application/x-taskbreak-preset');
      if (!raw) return;
      e.preventDefault();
      const preset = JSON.parse(raw);
      const rect = this.trackEl.getBoundingClientRect();
      const y = e.clientY - rect.top;
      const startMin = Math.min(1440 - preset.duration_minutes, this.yToSnappedMinute(y));
      this.onDropPreset(preset, startMin);
    });

    this.trackEl.addEventListener('dblclick', (e) => {
      if (e.target.closest('.time-block')) return;
      const rect = this.trackEl.getBoundingClientRect();
      const y = e.clientY - rect.top;
      const startMin = this.yToSnappedMinute(y);
      this.onDoubleClickEmpty(startMin);
    });
  }
}
