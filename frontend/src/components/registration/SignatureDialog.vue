<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue';
import BaseDialog from '../layout/BaseDialog.vue';
import SignaturePad from './SignaturePad.vue';

defineProps({ title: String, submitLabel: String, busy: Boolean, error: String });
defineEmits(['confirm', 'close']);
const portrait = window.matchMedia('(orientation: portrait)');
const oriented = ref(false);
function followScreen() {
  // The browser already provides a horizontal canvas after a physical rotation.
  if (!portrait.matches) oriented.value = false;
}
onMounted(() => portrait.addEventListener('change', followScreen));
onBeforeUnmount(() => portrait.removeEventListener('change', followScreen));
</script>

<template>
  <BaseDialog
    class="ink-dialog"
    :class="{ oriented }"
    :title="title"
    :saving="busy"
    :error="error"
    @close="$emit('close')"
  >
    <div class="ink-context muted"><slot /></div>
    <SignaturePad
      v-model:oriented="oriented"
      :busy="busy"
      :submit-label="submitLabel"
      @confirm="$emit('confirm', $event)"
    />
  </BaseDialog>
</template>

<style scoped>
.ink-dialog.base-dialog {
  width: min(750px, calc(100vw - 24px));
  --ink-room: calc(100dvh - 24px);
  overflow-wrap: anywhere;
}
.ink-dialog :deep(.dialog) {
  max-height: var(--ink-room);
}
.ink-dialog :deep(.dhead) {
  padding: 9px 16px;
}
.ink-dialog :deep(.dbody) {
  padding: 12px 16px;
  gap: 8px;
}
.ink-context {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
/* Let a portrait-locked phone use its long edge. Only the signing dialog turns. */
.ink-dialog.base-dialog.oriented {
  --ink-room: calc(100dvw - 24px);
  --ink-height: clamp(116px, calc(var(--ink-room) - 172px), 580px);
  width: calc(100dvh - 24px);
  inset: 50% auto auto 50%;
  margin: 0;
  transform: translate(-50%, -50%) rotate(90deg);
}
@media (orientation: landscape) and (max-height: 599px) {
  .ink-dialog.base-dialog {
    width: calc(100dvw - 24px);
    --ink-height: max(116px, calc(var(--ink-room) - 172px));
  }
}
/* Keep the controls and writing surface within reach on large classroom screens. */
@media (orientation: landscape) and (min-width: 1024px) and (min-height: 600px) {
  .ink-dialog.base-dialog {
    --ink-edge: clamp(12px, 1.1vw, 26px);
    --ink-height: clamp(136px, calc(50dvh - 176px), 680px);
    width: calc(50vw - var(--ink-edge));
    inset: auto auto var(--ink-edge) var(--ink-edge);
    margin: 0;
  }
}
</style>
