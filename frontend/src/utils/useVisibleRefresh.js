import { onMounted, onBeforeUnmount, watch } from 'vue';

// The view owns its first load and knows when an edit would make a refresh unsafe.
// Schedule the next read only after the preceding one settles.
export function useVisibleRefresh(refresh, delay = () => 15000) {
  let active = false, running = false, timer;
  function schedule() {
    clearTimeout(timer);
    if (active && !document.hidden && !running) timer = setTimeout(update, delay());
  }
  async function update() {
    clearTimeout(timer);
    if (!active || document.hidden || running) return;
    running = true;
    try {
      await refresh();
    } finally {
      running = false;
      schedule();
    }
  }
  // Browsers can emit both events when a tab returns to the foreground.
  function wake() {
    clearTimeout(timer);
    if (!document.hidden && !running) timer = setTimeout(update, 100);
  }
  watch(delay, schedule);
  onMounted(() => {
    active = true;
    document.addEventListener('visibilitychange', wake);
    window.addEventListener('focus', wake);
    schedule();
  });
  onBeforeUnmount(() => {
    active = false;
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', wake);
    window.removeEventListener('focus', wake);
  });
}
