<script setup>
import { computed, nextTick, onBeforeUnmount, reactive, ref, watch } from 'vue';
import { ArrowUpRight, Check, Copy, Download, Link2, Monitor, QrCode, RefreshCw } from 'lucide-vue-next';
import { taggedLink } from './campaign.js';

const p = defineProps({ channels:Array, programs:Array, available:Boolean, toast:Function });
const form = reactive({source:'',program:'',landing:'consult',campaign:'',content:''});
const channels = computed(()=>p.channels.filter(s=>s.key!=='unknown'));
const picked = computed(()=>channels.value.find(s=>s.key===form.source));
const course = computed(()=>p.programs.find(s=>s.id===form.program));
watch([channels,()=>p.programs],()=>{
  if (!picked.value) form.source=channels.value.find(s=>s.key==='xhs')?.key || channels.value[0]?.key || '';
  if (!course.value) form.program=p.programs[0]?.id || '';
},{immediate:true});
const created = computed(()=>p.available && picked.value && course.value ? taggedLink(location.origin,form) : null);
const box = ref(null), copied = ref(false), manual = ref(false);
const qr = ref(''), failed = ref(false), ready = ref(false);
let timer, clear;
function resetQr() {
  clearTimeout(timer);
  qr.value='';
  ready.value=failed.value=false;
  timer=setTimeout(()=>{qr.value=created.value?.qr || '';},260);
}
watch(created,()=>{
  copied.value=manual.value=false;
  resetQr();
},{immediate:true});
onBeforeUnmount(()=>{clearTimeout(timer);clearTimeout(clear);});
async function copy() {
  if (!created.value) return;
  const url=created.value.url;
  manual.value=false;
  try {
    await navigator.clipboard.writeText(url);
    if (url!==created.value?.url) return;
    copied.value=true;
    p.toast('已複製本機宣傳連結');
    clearTimeout(clear);
    clear=setTimeout(()=>{copied.value=false;},2200);
  } catch {
    if (url!==created.value?.url) return;
    manual.value=true;
    await nextTick();
    box.value?.focus();
    box.value?.select();
  }
}
</script>

<template>
  <div class="links">
    <div class="trial"><Monitor/><div><strong>只限這台電腦試用</strong>
      <p>請用「開啟試用頁」填寫虛構資料。手機或校外訪客無法開啟本機連結，二維碼僅供預覽。</p>
    </div></div>
    <section class="paper creator">
      <h2><Link2/>建立宣傳連結</h2>
      <p>為每個渠道和稿件設定不同標記，回到渠道報表即可比較成效。</p>
      <fieldset :disabled="!available">
        <label>宣傳渠道
          <select v-model="form.source"><option v-for="s in channels" :key="s.key" :value="s.key">{{s.label}}</option></select>
        </label>
        <label>意向班型
          <select v-model="form.program"><option v-for="s in programs" :key="s.id" :value="s.id">{{s.name}}</option></select>
        </label>
        <div class="wide">
          <strong>家長開啟後看到的頁面</strong>
          <div class="toggle">
            <label :class="{active:form.landing==='consult'}"><input type="radio" value="consult" v-model="form.landing"/>家長諮詢表</label>
            <label :class="{active:form.landing==='home'}"><input type="radio" value="home" v-model="form.landing"/>官網首頁</label>
          </div>
        </div>
        <label>活動名稱（選填）<input v-model="form.campaign" maxlength="64" placeholder="例如 春季招生" autocomplete="off"/></label>
        <label>稿件代號（選填）<input v-model="form.content" maxlength="64" placeholder="例如 筆記01" autocomplete="off"/></label>
      </fieldset>
      <p :class="{warn:available && !created}">活動及稿件各限 64 字，可用中英文、數字、空格、點、連字號與底線。不能填寫網址或連續 10 位數字。標記會出現在連結中，請勿填寫姓名或聯絡方式。</p>
    </section>
    <section class="paper output">
      <h2><QrCode/>連結預覽</h2>
      <template v-if="created">
        <div class="preview">
          <div class="qr">
            <img v-if="qr && !failed" :key="qr" :src="qr" loading="eager" alt="本機宣傳連結二維碼" @load="ready=true" @error="failed=true"/>
            <button v-if="failed" class="text" @click="resetQr"><RefreshCw/>重試</button>
            <span v-else-if="!qr">產生中…</span>
          </div>
          <div class="details">
            <strong>{{picked.label}}</strong>
            <p>{{course.name}} · {{form.landing==='home'?'官網首頁':'家長諮詢表'}}</p>
            <p v-if="failed" class="warn">無法取得二維碼，仍可開啟本機連結。</p>
            <a v-else-if="qr && ready" class="text" :href="qr" :download="'本機預覽-'+form.source+'-'+form.program+'.png'"><Download/>下載二維碼</a>
          </div>
        </div>
        <label>本機連結<textarea readonly ref="box" rows="3" :value="created.url" @focus="$event.target.select()"/></label>
        <div class="actions">
          <button type="button" class="btn" @click="copy"><Check v-if="copied"/><Copy v-else/>{{copied?'已複製':'複製連結'}}</button>
          <a :href="created.url" target="_blank" rel="noopener noreferrer" class="btn primary">開啟試用頁<ArrowUpRight/></a>
        </div>
        <p v-if="manual" role="status" class="warn">瀏覽器未允許自動複製，請手動複製已選取的連結。</p>
      </template>
      <p v-else role="status">{{available?'請核對渠道、班型及標記格式。':'本機官網尚未啟用，暫時無法產生連結。'}}</p>
    </section>
  </div>
</template>

<style scoped>
.links {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--page-gap);align-items:start}
.trial,h2,.actions,.preview,a,.toggle label {display:flex;align-items:center;gap:9px}
.trial {align-items:flex-start;grid-column:1/-1;padding:14px 18px;color:var(--info);background:var(--brand-bg);border-radius:12px}
.trial svg {margin-top:2px}
.trial p {margin-top:3px}
.paper {padding:clamp(16px,2vw,28px)}
h2 {font-size:17px}
h2 svg {color:var(--brand);width:20px;height:20px}
p {margin-top:9px;color:var(--text-secondary);font-size:13px;line-height:1.7}
p.warn {color:var(--warning)}
fieldset,.toggle {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 14px}
fieldset {margin:22px 0 12px;min-width:0;border:0;padding:0}
label,.wide {display:grid;gap:7px;min-width:0;font-weight:600;font-size:13.5px}
.wide {grid-column:1/-1}
.wide strong {font-weight:600}
select,input:not([type=radio]),textarea,.toggle label {width:100%;min-width:0;border:1px solid var(--border-strong);background:var(--bg-surface);border-radius:9px;font-weight:400;padding:9px 11px;font-size:14px}
.toggle label {cursor:pointer;gap:6px}
.toggle {gap:10px}
.toggle input {accent-color:var(--brand);margin:0}
.toggle label.active {border-color:var(--brand);color:var(--brand);background:var(--brand-bg);font-weight:600}
textarea {background:var(--bg-subtle);font-size:13px;word-break:break-all;resize:vertical;color:var(--text-secondary)}
.preview {padding:18px 0;gap:20px}
.qr {background:white;padding:2px;display:grid;place-items:center;border:1px solid var(--border-subtle);border-radius:10px;width:clamp(120px,14vw,158px);aspect-ratio:1;flex:none;color:var(--text-muted)}
img {display:block;width:100%}
.details {min-width:0;overflow-wrap:anywhere}
.details strong {font-size:18px}
.details p {margin:5px 0 10px}
a {text-decoration:none;justify-content:center;white-space:nowrap}
a.text {display:inline-flex;padding-left:0;gap:6px}
.actions {margin-top:15px;flex-wrap:wrap}
.actions>* {flex:1}
@media(max-width:990px){.links{grid-template-columns:minmax(0,1fr)}}
@media(max-width:510px){fieldset{grid-template-columns:minmax(0,1fr);gap:14px}.toggle label{padding:9px 6px;font-size:13px}.trial{padding:12px}.preview{gap:12px}.actions .btn{padding:0 9px;font-size:13px}}
@media(max-width:350px){.toggle{grid-template-columns:1fr}.preview{flex-wrap:wrap}}
</style>
