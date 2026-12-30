<script setup>
import { Inbox } from 'lucide-vue-next';
defineProps({ icon: [Object, Function], title: { type: String, required: true }, description: String });
</script>
<template>
  <div class="empty-state" role="status">
    <span class="empty-icon"><component :is="icon || Inbox" /></span>
    <h3>{{ title }}</h3>
    <p v-if="description">{{ description }}</p>
    <div v-if="$slots.default" class="rack"><slot /></div>
  </div>
</template>
