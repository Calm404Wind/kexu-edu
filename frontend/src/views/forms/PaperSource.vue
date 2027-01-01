<script setup>
import { ref, computed, watch } from 'vue';
import { ScanLine, Upload, RotateCw, ZoomIn, ZoomOut, Maximize, X, Copy } from 'lucide-vue-next';
import { readPhoto } from './sheet.js';
const p = defineProps(['src', 'name', 'readonly', 'saved', 'toast', 'api']);
const emit = defineEmits(['photo', 'busy', 'error']);
const scale = ref(1),
  turns = ref(0),
  ratio = ref(1),
  picker = ref(null);
const odd = computed(() => turns.value % 2 === 1);
const box = computed(() => ({
  width: scale.value * 100 + '%',
  aspectRatio: String(odd.value ? 1 / ratio.value : ratio.value),
}));
const transform = computed(() => ({
  width: (odd.value ? ratio.value : 1) * 100 + '%',
  transform: 'translate(-50%,-50%) rotate(' + turns.value * 90 + 'deg)',
}));
const lang = ref('zh-Hans-CN'),
  ocr = ref(''),
  recognizing = ref(false),
  transcript = ref(null);
watch(
  () => p.src,
  () => {
    scale.value = 1;
    turns.value = 0;
    ocr.value = '';
  },
);
async function recognize() {
  emit('error', '');
  emit('busy', true);
  recognizing.value = true;
  ocr.value = '';
  try {
    const result = await p.api('forms/ocr', 'POST', { file: p.src, lang: lang.value });
    ocr.value = result.lines.join('\n');
    if (!ocr.value.trim()) emit('error', '未辨識到文字，請確認照片清晰、方向正確，或對照照片手動補錄。');
  } catch (e) {
    emit('error', e.message);
  } finally {
    recognizing.value = false;
    emit('busy', false);
  }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(ocr.value);
    p.toast('已複製辨識結果');
  } catch {
    transcript.value.select();
    p.toast('已選取文字，請按 Ctrl+C 複製。');
  }
}
async function upload(e) {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  emit('busy', true);
  emit('error', '');
  try {
    const img = await readPhoto(file);
    emit('photo', img.file, img.filename);
    if (img.compressed) p.toast('圖片已縮小，請先放大檢查文字是否清晰。');
  } catch (err) {
    emit('error', err.message);
  } finally {
    emit('busy', false);
  }
}
</script>
<template>
  <section class="board viewer" aria-label="紙本影像">
    <input ref="picker" hidden type="file" accept="image/jpeg,image/png,image/webp" @change="upload" />
    <div class="card-heading">
      <ScanLine /><strong>紙本影像</strong>
      <span class="spacer" />
      <template v-if="src">
        <button class="bare" aria-label="縮小" :disabled="scale <= 0.5" @click="scale -= 0.25">
          <ZoomOut />
        </button>
        {{ Math.round(100 * scale) }}%
        <button class="bare" aria-label="放大" :disabled="scale >= 4" @click="scale += 0.25">
          <ZoomIn />
        </button>
        <button class="bare" aria-label="旋轉影像" @click="turns = (turns + 1) % 4"><RotateCw /></button>
        <button class="bare" aria-label="符合寬度" @click="scale = 1"><Maximize /></button>
      </template>
    </div>
    <div class="canvas" v-if="src">
      <div class="box" :style="box">
        <img
          :src="src"
          :alt="name || '紙本原件'"
          :style="transform"
          @load="ratio = $event.target.naturalWidth / $event.target.naturalHeight"
        />
      </div>
    </div>
    <div class="placeholder" v-else>
      <ScanLine />
      <h3>{{ readonly ? '沒有附圖' : '對照照片逐筆補錄' }}</h3>
      <p v-if="!readonly">可直接看紙本填寫。每批可附一張 JPG、PNG 或 WebP，照片只供人工核對。</p>
      <button class="btn" v-if="!readonly" @click="picker.click()"><Upload />拍照或選圖</button>
    </div>
    <div v-if="src" class="card-footer">
      <span class="caption">{{ name }}</span>
      <span class="spacer" />
      <template v-if="!readonly && !saved">
        <button class="text" @click="picker.click()">換一張</button>
        <button class="bare" aria-label="移除照片" @click="emit('photo', '', '')"><X /></button>
      </template>
    </div>
    <section v-if="src" class="ocr">
      <div class="rack">
        <select v-model="lang" aria-label="辨識語言">
          <option value="zh-Hans-CN">簡體中文</option>
          <option value="zh-Hant-TW">繁體中文</option>
          <option value="en-US">英文</option>
        </select>
        <button class="btn" @click="recognize">
          <ScanLine />{{ recognizing ? '正在辨識…' : '本機文字辨識' }}
        </button>
        <button v-if="ocr" class="text" @click="copy"><Copy />複製</button>
      </div>
      <textarea ref="transcript" v-if="ocr" rows="6" :value="ocr" aria-label="辨識文字" readonly></textarea>
      <small>依原圖方向辨識，文字僅供參考。請逐筆核對金額與姓名，系統不會自動填表。</small>
    </section>
  </section>
</template>
<style scoped>
.viewer {
  min-width: 0;
  align-self: start;
}
.ocr {
  border-top: 1px solid var(--border-subtle);
  padding: 12px 15px;
  display: grid;
  gap: 9px;
}
.ocr select,
.ocr textarea {
  border: 1px solid var(--border-strong);
  padding: 7px 9px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
}
.ocr textarea {
  width: 100%;
  resize: vertical;
}
.ocr small {
  color: var(--text-muted);
}
.card-heading {
  gap: 5px;
  padding: 13px;
  font-size: 13px;
}
.card-heading strong {
  font-size: 14px;
}
.canvas {
  height: clamp(300px, 52dvh, 660px);
  overflow: auto;
  background: var(--bg-muted);
}
.box {
  margin: auto;
  position: relative;
  overflow: hidden;
}
.box img {
  position: absolute;
  top: 50%;
  left: 50%;
}
.caption {
  font-size: 13px;
  color: var(--text-muted);
  overflow-wrap: anywhere;
}
.placeholder {
  display: grid;
  text-align: center;
  justify-items: center;
  align-content: center;
  gap: 10px;
  min-height: 340px;
  padding: 24px;
  background: var(--bg-subtle);
}
.placeholder > svg {
  width: 36px;
  height: 36px;
  color: var(--brand);
}
.placeholder p {
  max-width: 30ch;
}
@media (max-width: 900px) {
  .canvas {
    height: 36dvh;
  }
  .placeholder {
    min-height: 185px;
  }
}
</style>
