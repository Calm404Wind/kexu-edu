<script setup>
import EmptyState from './EmptyState.vue';
defineProps({ empty: Boolean, stickyFirstCol: Boolean, emptyTitle: String });
</script>
<template>
  <section class="table-card board" :class="{ 'sticky-first-col': stickyFirstCol }">
    <div v-if="$slots.header" class="card-heading"><slot name="header" /></div>
    <slot v-if="empty" name="empty"><EmptyState :title="emptyTitle || '暫無資料'" /></slot>
    <div v-else class="scroll"><slot /></div>
    <div v-if="$slots.footer" class="card-footer"><slot name="footer" /></div>
  </section>
</template>
