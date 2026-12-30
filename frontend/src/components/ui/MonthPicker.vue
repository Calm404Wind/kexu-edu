<script setup>
import { ChevronLeft, ChevronRight } from 'lucide-vue-next';
const props = defineProps({
  modelValue: String,
  label: { type: String, default: '月份' },
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue']);
function step(n) {
  const [year, month] = props.modelValue.split('-').map(Number);
  const value = new Date(Date.UTC(year, month - 1 + n, 1)).toISOString().slice(0, 7);
  if (value >= '1900-01' && value <= '2099-12') emit('update:modelValue', value);
}
function select(e) {
  const value = e.target.value;
  if (value >= '1900-01' && value <= '2099-12') emit('update:modelValue', value);
  else e.target.value = props.modelValue;
}
</script>
<template>
  <div class="datebar month-picker">
    <span>{{ label }}</span>
    <button
      type="button"
      class="bare"
      :disabled="disabled || modelValue === '1900-01'"
      aria-label="上一個月"
      @click="step(-1)"
    >
      <ChevronLeft />
    </button>
    <input
      type="month"
      :aria-label="label"
      :value="modelValue"
      min="1900-01"
      max="2099-12"
      :disabled="disabled"
      @change="select"
    />
    <button
      type="button"
      class="bare"
      :disabled="disabled || modelValue === '2099-12'"
      aria-label="下一個月"
      @click="step(1)"
    >
      <ChevronRight />
    </button>
  </div>
</template>
