<script setup>
import { ref, watch, nextTick, onMounted } from 'vue';
const props = defineProps({
  items: { type: Array, required: true },
  modelValue: [String, Number],
  disabled: Boolean,
  label: { type: String, default: '頁內分頁' },
});
const emit = defineEmits(['update:modelValue']);
const strip = ref(null);
function center() {
  const el = strip.value?.querySelector('[aria-pressed="true"]');
  if (!el) return;
  const bar = strip.value;
  if (el.offsetLeft < bar.scrollLeft || el.offsetLeft + el.offsetWidth > bar.clientWidth + bar.scrollLeft)
    bar.scrollLeft = el.offsetLeft - (bar.clientWidth - el.offsetWidth) / 2;
}
watch(
  () => props.modelValue,
  () => nextTick(center),
);
onMounted(center);
function move(e) {
  const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End'];
  if (!keys.includes(e.key)) return;
  const buttons = [...strip.value.querySelectorAll('button:enabled')];
  if (!buttons.length) return;
  e.preventDefault();
  const index = buttons.indexOf(e.target);
  buttons[
    e.key === 'Home'
      ? 0
      : e.key === 'End'
        ? buttons.length - 1
        : (index + buttons.length + (e.key === 'ArrowLeft' ? -1 : 1)) % buttons.length
  ].focus();
}
</script>
<template>
  <div class="page-tabs" ref="strip" role="group" :aria-label="label" @keydown="move">
    <button
      v-for="t in items"
      :key="t.key"
      :disabled="disabled || t.disabled"
      :aria-pressed="modelValue === t.key"
      type="button"
      @click="emit('update:modelValue', t.key)"
    >
      <component v-if="t.icon" :is="t.icon" />{{ t.label
      }}<span v-if="t.count != null" class="tab-badge">{{ t.count }}</span>
    </button>
  </div>
</template>
