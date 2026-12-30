<script setup>
import { ref, computed } from 'vue';
import { X } from 'lucide-vue-next';
import SearchInput from '../ui/SearchInput.vue';
const props = defineProps({
  search: String,
  placeholder: String,
  disabled: Boolean,
  count: Number,
  filters: Array,
});
const emit = defineEmits(['update:search']);
const searching = ref(false);
const active = computed(() => (props.filters || []).filter(Boolean));
</script>
<template>
  <div class="data-toolbar" :aria-busy="searching">
    <div
      v-if="search !== undefined || $slots.default || count != null || active.length"
      class="toolbar-filters"
    >
      <SearchInput
        v-if="search !== undefined"
        :model-value="search"
        :placeholder="placeholder"
        :disabled="disabled"
        @update:model-value="emit('update:search', $event)"
        @pending="searching = $event"
      />
      <slot />
      <button
        v-for="f in active"
        :key="f.label"
        type="button"
        :disabled="disabled"
        class="filter-chip"
        :aria-label="'移除篩選 ' + f.label"
        @click="f.clear()"
      >
        {{ f.label }}<X />
      </button>
      <span v-if="count != null" class="result-count" aria-live="polite">共 {{ count }} 筆</span>
    </div>
    <div v-if="$slots.actions" class="toolbar-actions"><slot name="actions" :searching="searching" /></div>
  </div>
</template>
