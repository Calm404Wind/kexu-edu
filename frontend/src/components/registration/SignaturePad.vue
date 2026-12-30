<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { Check, Eraser, PenLine, RotateCcw, RotateCw, Undo2 } from 'lucide-vue-next';
import { fitInk, inkPoint } from '../../utils/signature.js';

const props = defineProps({ busy: Boolean, submitLabel: { type: String, default: '確認簽名' } });
const emit = defineEmits(['confirm']);
const oriented = defineModel('oriented', { type: Boolean, default: false });
const canvas = ref(null);
const count = ref(0);
const drawing = ref(false);
const message = ref('');
const strokes = [];
let observer,
  pointer = null,
  inkScale = 1,
  pointCount = 0;

function resize() {
  const el = canvas.value;
  if (!el?.clientWidth || !el.clientHeight) return;
  const scale = Math.min(2.5, 2000 / Math.max(el.clientWidth, el.clientHeight));
  const width = Math.max(100, Math.round(scale * el.clientWidth));
  const height = Math.max(100, Math.round(scale * el.clientHeight));
  if (width === el.width && height === el.height) return;
  inkScale = fitInk(strokes, el, width, height, inkScale);
  el.width = width;
  el.height = height;
  redraw();
}
function redraw() {
  const el = canvas.value;
  const pen = el.getContext('2d');
  pen.clearRect(0, 0, el.width, el.height);
  pen.lineWidth = Math.max(3, (2.6 * el.width) / el.clientWidth);
  pen.lineJoin = pen.lineCap = 'round';
  pen.strokeStyle = getComputedStyle(el).color;
  for (const line of strokes) {
    pen.beginPath();
    pen.moveTo(...line[0]);
    for (const point of line) pen.lineTo(...point);
    pen.stroke();
  }
  count.value = strokes.length;
}
function begin(e) {
  if (props.busy || pointer !== null || e.button !== 0) return;
  if (strokes.length >= 150 || pointCount >= 12000) {
    message.value = '已達書寫上限，請退一筆或重寫。';
    return;
  }
  resize();
  if (!strokes.length) inkScale = Math.min(canvas.value.width, canvas.value.height);
  canvas.value.setPointerCapture(e.pointerId);
  pointer = e.pointerId;
  drawing.value = true;
  message.value = '';
  strokes.push([]);
  move(e);
}
function move(e) {
  if (e.pointerId !== pointer) return;
  const el = canvas.value;
  const r = el.getBoundingClientRect();
  if (!r.width || !r.height) return;
  const line = strokes.at(-1);
  const events = e.getCoalescedEvents?.();
  for (const point of events?.length ? events : [e]) {
    const [x, y] = inkPoint(point, r, el, oriented.value);
    const prev = line.at(-1);
    if (prev && Math.hypot(x - prev[0], y - prev[1]) < 1.5) continue;
    if (pointCount >= 12000) {
      message.value = '已達書寫上限，最後一筆可能不完整。請退一筆或重寫。';
      break;
    }
    line.push([x, y]);
    pointCount++;
  }
  redraw();
}
function finish(e) {
  if (e.pointerId !== pointer) return;
  if (e.type === 'pointerup') move(e);
  pointer = null;
  drawing.value = false;
}
function undo(all) {
  if (all) {
    strokes.length = pointCount = 0;
  } else if (strokes.length) pointCount -= strokes.pop().length;
  message.value = '';
  redraw();
}
function confirm() {
  if (props.busy || drawing.value) return;
  const { width, height } = canvas.value;
  const lines = strokes.map((line) => line.map(([x, y]) => [Math.round(x), Math.round(y)]));
  if (!lines.some((line) => line.some(([x, y]) => Math.hypot(x - line[0][0], y - line[0][1]) >= 6))) {
    message.value = '請在簽名區手寫姓名，單次點按無法提交。';
    return;
  }
  emit('confirm', { width, height, strokes: lines });
}
onMounted(() => {
  observer = new ResizeObserver(resize);
  observer.observe(canvas.value);
  resize();
});
onBeforeUnmount(() => observer?.disconnect());
</script>

<template>
  <section class="ink-pad" :aria-busy="busy">
    <div class="ink-paper">
      <canvas
        ref="canvas"
        aria-label="手寫簽名區"
        @pointerdown.prevent="begin"
        @pointermove="move"
        @pointerup="finish"
        @pointercancel="finish"
        @lostpointercapture="finish"
        @contextmenu.prevent
      />
      <div v-if="!count" class="placeholder"><PenLine />請在這裡手寫姓名</div>
    </div>
    <div class="ink-actions">
      <button
        type="button"
        class="btn ink-flip"
        :disabled="busy || drawing"
        :aria-pressed="oriented"
        @click="oriented = !oriented"
      >
        <RotateCcw v-if="oriented" /><RotateCw v-else />{{ oriented ? '回到直向' : '橫向簽名' }}
      </button>
      <button type="button" class="btn" :disabled="busy || drawing || !count" @click="undo(false)">
        <Undo2 />退一筆
      </button>
      <button type="button" class="btn" :disabled="busy || drawing || !count" @click="undo(true)">
        <Eraser />重寫
      </button>
      <button type="button" class="btn primary" :disabled="busy || drawing || !count" @click="confirm">
        <Check />{{ busy ? '儲存中…' : submitLabel }}
      </button>
    </div>
    <p v-if="message" role="alert" class="notice">{{ message }}</p>
  </section>
</template>

<style scoped>
.ink-pad {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}
.ink-paper {
  position: relative;
  border: 1px dashed var(--brand-border);
  border-radius: var(--radius-md);
  overflow: hidden;
  background: var(--bg-subtle);
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
}
.ink-paper::before {
  content: '';
  position: absolute;
  inset: 77% 6% auto;
  border-top: 1px solid var(--border-strong);
}
canvas {
  position: relative;
  display: block;
  width: 100%;
  height: var(--ink-height, clamp(185px, 32vw, 370px));
  color: var(--text-heading);
  cursor: crosshair;
  touch-action: none;
}
.placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  color: var(--text-muted);
  pointer-events: none;
  font-size: 16px;
}
.ink-actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.ink-actions .btn {
  min-height: 44px;
  padding-inline: 10px;
}
.ink-actions .primary {
  margin-left: auto;
}
.ink-actions .ink-flip {
  color: var(--brand);
  background: var(--brand-bg);
  border-color: var(--brand-border);
}
@media (orientation: landscape) {
  .ink-flip {
    display: none;
  }
}
@media (max-width: 500px) {
  .ink-actions .btn {
    padding-inline: 7px;
  }
  .ink-actions .btn svg {
    display: none;
  }
}
@media (max-width: 370px) {
  .ink-actions {
    gap: 4px;
  }
  .ink-actions .btn {
    font-size: 12px;
    padding-inline: 5px;
  }
}
</style>
