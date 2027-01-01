<script setup>
defineOptions({ inheritAttrs: false });
function reload() {
  window.location.reload();
}
</script>

<template>
  <section class="board block" role="alert">
    <h2>此功能暫時無法載入</h2>
    <p>連線可能中斷，或系統剛完成更新。請保留尚未儲存的內容，再重新載入這個分頁。</p>
    <button type="button" class="btn primary" @click="reload">重新載入分頁</button>
  </section>
</template>
