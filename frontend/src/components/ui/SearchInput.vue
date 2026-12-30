<script setup>
import { Search, X } from 'lucide-vue-next';
import { ref, watch } from 'vue';
import { useDebounce } from '../../utils/useDebounce.js';
const props = defineProps({
  modelValue: String,
  placeholder: { type: String, default: '搜尋' },
  disabled: Boolean,
});
const emit = defineEmits(['update:modelValue', 'pending']);
const field = ref(null),
  input = ref(props.modelValue || '');
const result = useDebounce(input);
watch(input, (value) => emit('pending', value !== props.modelValue), { flush: 'sync' });
watch(
  () => props.modelValue,
  (value) => {
    input.value = value || '';
    emit('pending', false);
  },
);
watch(result, (value) => {
  if (value !== props.modelValue) emit('update:modelValue', value);
  emit('pending', false);
});
function clear() {
  input.value = '';
  field.value?.focus();
}
</script>
<template>
  <div class="search-input">
    <Search />
    <input
      ref="field"
      v-model="input"
      :disabled="disabled"
      :placeholder="placeholder"
      :aria-label="placeholder"
      autocomplete="off"
      @keydown.esc="!$event.isComposing && clear()"
    />
    <button v-if="input" type="button" :disabled="disabled" class="bare" aria-label="清除搜尋" @click="clear">
      <X />
    </button>
  </div>
</template>
