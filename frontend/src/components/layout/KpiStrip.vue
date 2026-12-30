<script setup>
import { ChartNoAxesColumn } from 'lucide-vue-next';
defineProps({ items: { type: Array, required: true } });
</script>
<template>
  <div class="kpi-strip">
    <component
      :is="item.action ? 'button' : 'div'"
      v-for="item in items"
      :key="item.label"
      :type="item.action ? 'button' : undefined"
      class="kpi-tile"
      :class="'tone-' + (item.tone || 'brand')"
      @click="item.action?.()"
    >
      <span class="kpi-icon"><component :is="item.icon || ChartNoAxesColumn" /></span>
      <span class="kpi-content"
        ><span>{{ item.label }}</span
        ><strong
          >{{ item.value }}<small v-if="item.unit">{{ item.unit }}</small></strong
        ></span
      >
    </component>
  </div>
</template>
