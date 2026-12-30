<script setup>
import { computed } from 'vue';
const props = defineProps({ ink: { type: Object, required: true } });
const bounds = computed(() => {
  let x0 = props.ink.width,
    x1 = 0,
    y0 = props.ink.height,
    y1 = 0;
  for (const line of props.ink.strokes) {
    for (const [x, y] of line) {
      x0 = Math.min(x0, x);
      y0 = Math.min(y0, y);
      x1 = Math.max(x1, x);
      y1 = Math.max(y1, y);
    }
  }
  return [x0 - 10, y0 - 10, x1 - x0 + 20, y1 - y0 + 20].join(' ');
});
</script>

<template>
  <svg
    xmlns="http://www.w3.org/2000/svg"
    :viewBox="bounds"
    class="ink-preview"
    role="img"
    aria-label="手寫簽名"
    stroke="currentColor"
    stroke-linecap="round"
    stroke-linejoin="round"
    fill="none"
  >
    <polyline
      v-for="(line, i) in ink.strokes"
      :key="i"
      :points="line.length === 1 ? [line[0], line[0]].join(' ') : line.join(' ')"
      vector-effect="non-scaling-stroke"
    />
  </svg>
</template>

<style scoped>
.ink-preview {
  display: block;
  width: 100%;
  height: 64px;
  color: var(--text-heading);
  stroke-width: 1.5;
}
</style>
