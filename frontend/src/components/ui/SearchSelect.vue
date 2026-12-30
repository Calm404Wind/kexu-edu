<script setup>
import { ref, computed, watch, nextTick, useId } from 'vue';
import { ChevronDown, Search, ChevronLeft, ChevronRight } from 'lucide-vue-next';
const props = defineProps({
  options: { type: Array, required: true },
  modelValue: String,
  label: String,
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue']);
const id = useId(),
  field = ref(null),
  panel = ref(null);
const open = ref(false),
  text = ref(''),
  active = ref(-1);
const pos = computed(() => props.options.indexOf(props.modelValue));
const results = computed(() => {
  const filter = text.value.trim().toLocaleLowerCase();
  return filter ? props.options.filter((n) => n.toLocaleLowerCase().includes(filter)) : props.options;
});
function highlight(i) {
  active.value = i;
  nextTick(() => panel.value?.children[i]?.scrollIntoView({ block: 'nearest' }));
}
function show() {
  if (open.value || !props.options.length) return;
  text.value = '';
  open.value = true;
  highlight(Math.max(0, props.options.indexOf(props.modelValue)));
}
function close() {
  open.value = false;
  text.value = '';
  active.value = -1;
}
function select(n) {
  if (!n) return;
  emit('update:modelValue', n);
  close();
  field.value.focus({ preventScroll: true });
}
function input(e) {
  show();
  text.value = e.target.value;
  highlight(results.value.length ? 0 : -1);
}
function key(e) {
  if (e.isComposing || e.keyCode === 229) return;
  if (e.key === 'Escape' && open.value) {
    e.stopPropagation();
    e.preventDefault();
    close();
    return;
  }
  if (e.key === 'Enter' && open.value) {
    e.preventDefault();
    select(results.value[active.value]);
    return;
  }
  if (!['ArrowDown', 'ArrowUp'].includes(e.key)) return;
  e.preventDefault();
  show();
  const n = results.value.length;
  highlight(n ? (active.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : -1);
}
watch(() => props.modelValue, close);
</script>
<template>
  <div class="pick-resource">
    <button
      type="button"
      class="btn"
      :title="'上一個' + label"
      :aria-label="'上一個' + label"
      :disabled="disabled || pos <= 0"
      @click="emit('update:modelValue', options[pos - 1])"
    >
      <ChevronLeft />
    </button>
    <div class="searchselect">
      <Search class="glass" aria-hidden="true" />
      <input
        ref="field"
        role="combobox"
        type="text"
        autocomplete="off"
        :aria-label="'選擇' + label"
        aria-autocomplete="list"
        :aria-expanded="open"
        :aria-controls="id"
        :aria-activedescendant="open && active >= 0 ? id + '-' + active : undefined"
        :disabled="disabled || !options.length"
        :placeholder="open ? modelValue || '輸入關鍵字' : '尚無資料'"
        :value="open ? text : modelValue"
        :title="modelValue"
        @focus="show"
        @click="show"
        @blur="close"
        @keydown="key"
        @input="input"
      />
      <ChevronDown class="chevron" aria-hidden="true" />
      <div
        ref="panel"
        v-show="open"
        class="options"
        role="listbox"
        :aria-label="label"
        :id="id"
        @mousedown.prevent
      >
        <div
          role="option"
          v-for="(n, i) in results"
          :key="n"
          :id="id + '-' + i"
          :aria-selected="n === modelValue"
          :class="{ active: i === active }"
          @mouseenter="active = i"
          @click="select(n)"
        >
          {{ n }}
        </div>
        <div v-if="!results.length" role="status" class="no-options">沒有相符的資料</div>
      </div>
    </div>
    <button
      type="button"
      class="btn"
      :title="'下一個' + label"
      :aria-label="'下一個' + label"
      :disabled="disabled || pos < 0 || pos >= options.length - 1"
      @click="emit('update:modelValue', options[pos + 1])"
    >
      <ChevronRight />
    </button>
  </div>
</template>
<style scoped>
.searchselect {
  position: relative;
  min-width: 0;
  flex: 1;
}
input {
  height: 38px;
  min-width: 0;
  width: 100%;
  padding: 0 29px 0 34px;
  font-size: 14px;
  font-weight: 600;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg-surface);
  text-overflow: ellipsis;
}
input:focus {
  outline: 2px solid var(--focus-ring);
  outline-offset: 0;
  border-color: var(--brand);
}
.glass,
.chevron {
  position: absolute;
  left: 11px;
  top: 11px;
  width: 16px;
  height: 16px;
  pointer-events: none;
  color: var(--text-muted);
}
.chevron {
  left: auto;
  right: 9px;
}
.options {
  position: absolute;
  left: 0;
  top: calc(100% + 6px);
  width: max-content;
  max-width: min(76vw, 380px);
  min-width: 100%;
  max-height: min(37dvh, 340px);
  overflow: auto;
  overscroll-behavior: contain;
  z-index: 3;
  border: 1px solid var(--border-subtle);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  padding: 4px;
  box-shadow: var(--shadow-float);
}
.options div {
  padding: 8px 10px;
  cursor: pointer;
  border-radius: var(--radius-sm);
  overflow-wrap: anywhere;
}
.options [aria-selected='true'] {
  color: var(--brand);
  font-weight: 700;
}
.options .active {
  background: var(--brand-bg);
}
.options .no-options {
  color: var(--text-muted);
  cursor: default;
}
@media (max-width: 600px) {
  input {
    font-size: 16px;
  }
}
</style>
