<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { Printer, X } from 'lucide-vue-next';
const p = defineProps(['api', 'month', 'serial', 'kind']);
const emit = defineEmits(['close']);
const image = ref(''),
  ready = ref(false),
  failure = ref(''),
  close = ref(null);
const local = ['127.0.0.1', 'localhost'].includes(location.hostname);
const host = document.getElementById('app');
const prior = host.inert,
  focused = document.activeElement;
async function load() {
  try {
    const response = await p.api('forms/qr', 'POST', { month: p.month, kind: p.kind.key, serial: p.serial });
    image.value = response.image;
  } catch (e) {
    failure.value = e.message;
  }
}
function escape(e) {
  if (e.key === 'Escape' && !e.isComposing) emit('close');
}
function print() {
  window.print();
}
onMounted(() => {
  host.inert = true;
  document.body.classList.add('blank-form-open');
  document.addEventListener('keydown', escape);
  close.value.focus();
  load();
});
onBeforeUnmount(() => {
  document.removeEventListener('keydown', escape);
  document.body.classList.remove('blank-form-open');
  host.inert = prior;
  focused?.focus();
});
</script>
<template>
  <Teleport to="body">
    <section class="blank-sheet" role="dialog" aria-modal="true" aria-label="空白表單預覽">
      <div class="top">
        <button ref="close" class="btn" @click="emit('close')"><X />關閉預覽</button>
        <p>
          {{
            local
              ? '目前二維碼僅限本機。要讓手機掃碼，請改由校內 HTTPS 入口列印。'
              : '掃碼後仍須連接校內網絡，並以授權帳號登入。'
          }}每張紙請使用不同編號。列印不會建立批次。
        </p>
        <button class="btn primary" :disabled="!ready && !failure" @click="print">
          <Printer />列印或存 PDF
        </button>
      </div>
      <div v-if="failure" class="error">{{ failure }} 可列印無二維碼版本，日後依編號手動補錄。</div>
      <article>
        <header>
          <div>
            <h1>{{ kind.title }}</h1>
            <div>
              所屬月份　{{ month }}　　紙本編號　<strong>{{ serial }}</strong>
            </div>
          </div>
          <div class="qr" v-if="!failure">
            <small>{{ local ? '僅供本機' : '掃碼補錄' }}</small>
            <img
              v-if="image"
              :src="image"
              @load="ready = true"
              @error="failure = '二維碼載入失敗。'"
              alt="表格補錄二維碼"
            />
            <small v-else>產生中…</small>
          </div>
        </header>
        <table>
          <thead>
            <tr>
              <th class="rowno">序</th>
              <th v-for="field in kind.fields" :key="field.key">{{ field.title }}</th>
              <th>簽名</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="i in 12" :key="i">
              <td class="rowno">{{ i }}</td>
              <td v-for="f in kind.fields" :key="f.key"></td>
              <td></td>
            </tr>
          </tbody>
        </table>
        <footer>
          <span>經辦人 __________________</span><span>覆核人 __________________</span
          ><span>日期 _______ 年 ____ 月 ____ 日</span>
        </footer>
      </article>
    </section>
  </Teleport>
</template>
<style scoped>
:global(body.blank-form-open) {
  overflow: hidden;
}
.blank-sheet {
  position: fixed;
  inset: 0;
  overflow: auto;
  padding: 20px;
  background: var(--bg-app);
  z-index: 1000;
}
article,
.top,
.error {
  max-width: 1080px;
  margin: auto;
}
article {
  padding: 20px;
  background: #fff;
  color: #111;
}
header,
.top,
footer,
.qr {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}
.top,
.error {
  margin-bottom: 14px;
}
.top {
  flex-wrap: wrap;
}
.top p {
  flex: 1 1 300px;
  font-size: 13px;
}
header {
  margin-bottom: 12px;
}
header strong {
  overflow-wrap: anywhere;
}
.qr img {
  width: 30mm;
  height: 30mm;
}
h1 {
  margin-bottom: 8px;
  color: #111;
}
table {
  table-layout: fixed;
  border-collapse: collapse;
}
td,
th,
table tr:last-child td {
  height: 10mm;
  border: 1px solid #444;
  text-align: center;
}
.rowno {
  width: 9mm;
}
footer {
  margin-top: 5mm;
}
@media screen {
  article {
    min-width: 840px;
  }
}
@media print {
  :global(body.blank-form-open) {
    overflow: visible;
  }
  :global(body.blank-form-open #app) {
    display: none !important;
  }
  .blank-sheet {
    position: static;
    overflow: visible;
    padding: 0;
    background: #fff;
  }
  .top,
  .error {
    display: none;
  }
  article {
    max-width: none;
    padding: 0;
    font-size: 10pt;
  }
  header {
    margin-bottom: 2mm;
  }
}
</style>
