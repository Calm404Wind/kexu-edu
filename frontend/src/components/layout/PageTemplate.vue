<script setup>
defineProps({ title: String, description: String });
</script>
<template>
  <section class="page-template">
    <div class="page-header">
      <div class="page-heading">
        <slot name="header"
          ><h1>{{ title }}</h1>
          <p v-if="description" class="page-desc">{{ description }}</p></slot
        >
      </div>
      <div v-if="$slots.context" class="page-context"><slot name="context" /></div>
      <Teleport v-if="$slots.actions" defer to="#page-actions"><slot name="actions" /></Teleport>
    </div>
    <slot name="subtabs" />
    <slot name="kpis" />
    <slot />
  </section>
</template>
