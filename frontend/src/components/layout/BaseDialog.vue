<script setup>
import { ref, watch, onMounted, onBeforeUnmount, useId } from 'vue';
import { X } from 'lucide-vue-next';
const props = defineProps({
  title: { type: String, required: true },
  busy: Boolean,
  saving: Boolean,
  error: String,
  bodyClass: String,
});
const emit = defineEmits(['close', 'submit']);
const el = ref(null),
  alert = ref(null);
watch(
  () => props.error,
  (message) => {
    if (message) alert.value?.scrollIntoView({ block: 'nearest' });
  },
  { flush: 'post' },
);
const titleId = useId();
let composing = false,
  ignoreCancel = false,
  backdropDown = false,
  timer;
function close() {
  if (!(props.busy || props.saving) && !composing) emit('close');
}
function cancel(e) {
  e.preventDefault();
  if (!ignoreCancel && !e.isComposing) close();
}
function onKey(e) {
  if (e.key !== 'Escape') return;
  e.stopPropagation();
  // Browsers can dispatch a native cancel after the IME ends composition.
  if (e.isComposing || composing || e.keyCode === 229) {
    ignoreCancel = true;
    clearTimeout(timer);
    timer = setTimeout(() => {
      ignoreCancel = false;
    }, 150);
    return;
  }
  e.preventDefault();
  close();
}
function outside(e) {
  if (e.target !== el.value) return false;
  const r = el.value.getBoundingClientRect();
  return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
}
function clicked(e) {
  if (backdropDown && outside(e)) close();
  backdropDown = false;
}
function submit(e) {
  if (!(props.busy || props.saving) && !composing && !e.isComposing) emit('submit');
}
onMounted(() => el.value.showModal());
onBeforeUnmount(() => {
  clearTimeout(timer);
  el.value?.close();
});
</script>
<template>
  <dialog
    ref="el"
    class="base-dialog"
    :aria-labelledby="titleId"
    :aria-busy="busy || saving"
    @cancel="cancel"
    @keydown="onKey"
    @compositionstart="composing = true"
    @compositionend="composing = false"
    @pointerdown="backdropDown = outside($event)"
    @click="clicked"
  >
    <form class="dialog" @submit.prevent="submit">
      <div class="dhead">
        <h2 :id="titleId">{{ title }}</h2>
        <button type="button" aria-label="關閉" class="bare" :disabled="busy || saving" @click="close">
          <X />
        </button>
      </div>
      <div class="dbody" :class="bodyClass" :inert="busy || saving">
        <slot />
        <div v-if="error" ref="alert" role="alert" class="error">{{ error }}<slot name="error" /></div>
      </div>
      <div v-if="$slots.footer" class="dfoot" :inert="busy || saving"><slot name="footer" /></div>
    </form>
  </dialog>
</template>
<style scoped>
.base-dialog {
  padding: 0;
  border: 0;
  border-radius: var(--radius-lg);
  width: min(490px, calc(100vw - 24px));
  max-width: none;
  max-height: none;
  overflow: visible;
  background: var(--bg-surface);
  color: var(--text-primary);
  box-shadow: var(--shadow-dialog);
}
.base-dialog::backdrop {
  background: var(--scrim);
}
.base-dialog .dialog {
  width: 100%;
  max-height: min(94dvh, calc(100dvh - 24px));
  box-shadow: none;
}
</style>
