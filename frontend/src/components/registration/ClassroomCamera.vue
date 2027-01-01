<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { Camera, Check, RefreshCw, SwitchCamera } from 'lucide-vue-next';

const props = defineProps({ busy: Boolean });
const emit = defineEmits(['confirm']);
const video = ref(null);
const state = ref('off');
const error = ref('');
const photo = ref('');
const cameras = ref([]);
let stream = null,
  openingTimer,
  generation = 0,
  selected = '';

function stop() {
  // An earlier permission request may resolve even after the panel has closed.
  generation++;
  clearTimeout(openingTimer);
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
  if (video.value) video.value.srcObject = null;
  state.value = 'off';
}
function pause() {
  if (state.value === 'live' || state.value === 'opening') {
    stop();
    error.value = '鏡頭已停止，請重新開啟。';
  }
}
function onVisibility() {
  if (document.hidden) pause();
}
async function start(deviceId = '') {
  if (props.busy) return;
  stop();
  photo.value = error.value = '';
  if (!navigator.mediaDevices?.getUserMedia) {
    error.value = '無法使用攝影頭。請在一體機使用受信任的校內 HTTPS 網址，並檢查瀏覽器相機權限。';
    return;
  }
  const gen = generation;
  state.value = 'opening';
  // A browser can leave getUserMedia pending indefinitely when its prompt is hidden.
  openingTimer = setTimeout(() => {
    if (gen !== generation || state.value !== 'opening') return;
    stop();
    error.value =
      '等候相機逾時。請切到拍照分頁，檢查網址列的相機權限後重試。若內置瀏覽器沒有提示，可用 Edge 或 Chrome 開啟同一課次。';
  }, 30000);
  const source = deviceId ? { deviceId: { exact: deviceId } } : { facingMode: { ideal: 'user' } };
  try {
    const media = await navigator.mediaDevices.getUserMedia({
      video: { ...source, width: { ideal: 1600 }, height: { ideal: 900 } },
      audio: false,
    });
    if (gen !== generation || document.hidden) {
      media.getTracks().forEach((track) => track.stop());
      if (gen === generation) pause();
      return;
    }
    stream = media;
    const track = media.getVideoTracks()[0];
    selected = track.getSettings().deviceId || deviceId;
    track.onended = () => {
      if (gen === generation) pause();
    };
    video.value.srcObject = media;
    await video.value.play();
    if (gen !== generation) return;
    clearTimeout(openingTimer);
    state.value = 'live';
    // Device enumeration is optional. A blocked device list must not interrupt a live feed.
    if (navigator.mediaDevices.enumerateDevices) {
      const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
      if (gen === generation)
        cameras.value = devices.filter((d) => d.kind === 'videoinput' && d.deviceId).map((d) => d.deviceId);
    }
  } catch (e) {
    if (gen !== generation) return;
    stop();
    error.value =
      e.name === 'NotAllowedError'
        ? '未獲相機權限。請允許此網站使用相機再重試。'
        : '無法開啟攝影頭。請檢查連線，並關閉正在使用攝影頭的其他程式。';
  }
}
function switchCamera() {
  const ids = cameras.value;
  start(ids[(ids.indexOf(selected) + 1) % ids.length]);
}
function capture() {
  if (state.value !== 'live' || props.busy) return;
  const v = video.value;
  if (!v.videoWidth || !v.videoHeight || v.readyState < 2) {
    error.value = '尚未取得畫面，請稍後重試。';
    return;
  }
  const frame = document.createElement('canvas');
  const ratio = Math.min(1, 1600 / Math.max(v.videoWidth, v.videoHeight));
  frame.width = Math.round(v.videoWidth * ratio);
  frame.height = Math.round(v.videoHeight * ratio);
  try {
    frame.getContext('2d').drawImage(v, 0, 0, frame.width, frame.height);
    for (const quality of [0.8, 0.65, 0.5, 0.35]) {
      const url = frame.toDataURL('image/jpeg', quality);
      if (!url.startsWith('data:image/jpeg;base64,')) break;
      const data = url.split(',')[1];
      if (!data || data.length * 0.75 > 1024 * 1024) continue;
      stop();
      photo.value = data;
      error.value = '';
      state.value = 'preview';
      return;
    }
    error.value = '無法將照片壓縮至 1 MB 以內，請重拍。';
  } catch {
    error.value = '拍攝失敗，請重新取景。';
  }
}
onMounted(() => {
  document.addEventListener('visibilitychange', onVisibility);
  window.addEventListener('pagehide', pause);
  start();
});
onBeforeUnmount(() => {
  document.removeEventListener('visibilitychange', onVisibility);
  window.removeEventListener('pagehide', pause);
  stop();
  photo.value = '';
});
</script>

<template>
  <section class="classroom-camera" :aria-busy="busy">
    <video v-show="state === 'live'" ref="video" autoplay muted playsinline aria-label="即時取景" />
    <img v-if="photo" :src="'data:image/jpeg;base64,' + photo" alt="待確認的課堂照片" />
    <p v-if="state === 'opening'" class="muted" role="status">
      正在開啟攝影頭，請在此分頁的相機提示選擇本次允許。若看不到提示，請檢查網址列的相機圖示。
    </p>
    <p v-if="error" class="notice" role="alert">{{ error }}</p>
    <div class="camera-actions">
      <template v-if="state === 'live'">
        <button v-if="cameras.length > 1" type="button" class="btn" :disabled="busy" @click="switchCamera">
          <SwitchCamera />切換鏡頭
        </button>
        <button type="button" class="btn primary" :disabled="busy" @click="capture"><Camera />拍攝</button>
      </template>
      <template v-else-if="state === 'preview'">
        <button type="button" class="btn" :disabled="busy" @click="start(selected)"><RefreshCw />重拍</button>
        <button type="button" class="btn primary" :disabled="busy" @click="emit('confirm', photo)">
          <Check />{{ busy ? '儲存中…' : '確認照片' }}
        </button>
      </template>
      <button v-else-if="state === 'off'" type="button" class="btn" :disabled="busy" @click="start()">
        <Camera />重新開啟鏡頭
      </button>
    </div>
  </section>
</template>

<style scoped>
.classroom-camera {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}
video,
img {
  display: block;
  width: 100%;
  max-height: 48dvh;
  object-fit: contain;
  border-radius: var(--radius-md);
  background: var(--bg-inverse);
}
.camera-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-2);
}
.camera-actions .btn {
  min-height: 44px;
}
</style>
