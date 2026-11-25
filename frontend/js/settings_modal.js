/**
 * System Settings Modal controller.
 */
import { api, showToast } from './api.js';

export function initSettingsModal({ getSettings, onSettingsSaved }) {
  const modal = document.getElementById('settings-modal');
  const form = document.getElementById('settings-form');
  const opacityInput = document.getElementById('sf-overlay-opacity');
  const opacityVal = document.getElementById('sf-opacity-val');

  opacityInput.addEventListener('input', () => {
    opacityVal.textContent = `${Math.round(Number(opacityInput.value) * 100)}%`;
  });

  document.getElementById('btn-test-overlay').addEventListener('click', async () => {
    try {
      await api.testOverlay();
      showToast('已彈出 10 秒預覽遮罩（按 Esc 關閉）', 'info');
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  function populate(s) {
    document.getElementById('sf-default-break').value = s.default_break_minutes;
    document.getElementById('sf-step').value = String(s.timeline_step_minutes);
    document.getElementById('sf-day-start').value = s.day_start_hour;
    document.getElementById('sf-day-end').value = s.day_end_hour;
    document.getElementById('sf-mini-size').value = s.mini_window_size || 'md';

    document.getElementById('sf-toast').checked = s.windows_toast_enabled;
    document.getElementById('sf-sound').checked = s.sound_enabled;
    document.getElementById('sf-overlay-enabled').checked = s.overlay.enabled;
    document.getElementById('sf-overlay-fullscreen').checked = s.overlay.fullscreen;
    document.getElementById('sf-overlay-dismiss').checked = s.overlay.allow_early_dismiss;
    opacityInput.value = s.overlay.opacity;
    opacityVal.textContent = `${Math.round(s.overlay.opacity * 100)}%`;

    document.getElementById('sf-autostart').checked = s.auto_start_windows;
  }

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const cur = getSettings();
    const payload = {
      ...cur,
      default_break_minutes: Number(document.getElementById('sf-default-break').value),
      timeline_step_minutes: Number(document.getElementById('sf-step').value),
      day_start_hour: Number(document.getElementById('sf-day-start').value),
      day_end_hour: Number(document.getElementById('sf-day-end').value),
      mini_window_size: document.getElementById('sf-mini-size').value,
      windows_toast_enabled: document.getElementById('sf-toast').checked,
      sound_enabled: document.getElementById('sf-sound').checked,
      auto_start_windows: document.getElementById('sf-autostart').checked,
      overlay: {
        ...cur.overlay,
        enabled: document.getElementById('sf-overlay-enabled').checked,
        fullscreen: document.getElementById('sf-overlay-fullscreen').checked,
        allow_early_dismiss: document.getElementById('sf-overlay-dismiss').checked,
        opacity: Number(opacityInput.value),
      },
    };

    try {
      const saved = await api.saveSettings(payload);
      onSettingsSaved(saved);
      modal.classList.add('hidden');
      showToast('設定已儲存', 'success');
    } catch (err) {
      showToast(err.message, 'error');
    }
  });

  return {
    open: async () => {
      try {
        const fresh = await api.getSettings();
        populate(fresh);
        modal.classList.remove('hidden');
      } catch (err) {
        showToast(err.message, 'error');
      }
    },
  };
}
