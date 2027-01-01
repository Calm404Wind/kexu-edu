<script setup>
import { computed, ref, watch } from 'vue';
import { BookOpen, ClipboardList, Download, FileText, FolderOpen, Paperclip, RefreshCw, Search, Upload } from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import PageTemplate from '../../components/layout/PageTemplate.vue';

const p = defineProps({item:Object, user:Object, api:Function, toast:Function});
const kinds = {book:'教材',exam:'試卷',material:'教學資料'};
const icons = {book:BookOpen,exam:ClipboardList,material:FileText};
const rows = ref([]), loading = ref(false), problem = ref(''), downloading = ref(null);
const query = ref(''), kind = ref(''), subject = ref('');
const dialog = ref(null), saving = ref(false), error = ref('');
defineExpose({ changedView:()=>!dialog.value && !saving.value });
const documentName = ref(''), file = ref(null), note = ref(''), shared = ref(false);
const canManage = computed(() => ['admin','academic','store'].includes(p.user.role));
const subjects = computed(() => [...new Set(rows.value.map(r=>r.subject).filter(Boolean))].sort());
const documents = computed(() => [...new Set(rows.value.map(r=>r.document))]);
const previous = computed(() => rows.value.find(r=>r.document===documentName.value.trim())?.version || 0);
const published = computed(() => rows.value.find(r=>r.document===documentName.value.trim() && r.shared));
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase();
  return rows.value.filter(r=>(!kind.value || r.kind===kind.value) && (!subject.value || r.subject===subject.value)
    && (!q || [r.document, r.filename, r.title, r.edition, r.code, r.subject].some(v=>v?.toLowerCase().includes(q))));
});
const size = bytes => bytes>=1048576 ? (bytes/1048576).toFixed(1)+' MB' : Math.ceil(bytes/1024)+' KB';
let request = 0;
async function load() {
  const turn = ++request;
  problem.value = '';
  loading.value = true;
  try {
    const data = await p.api('warehouse/files'+(p.item ? '?item_id='+p.item.id : ''));
    if (turn===request) {
      rows.value = data;
      if(!subjects.value.includes(subject.value)) subject.value = '';
    }
  } catch (e) {
    if(turn===request) problem.value=e.message;
  } finally {
    if(turn===request) loading.value=false;
  }
}
watch(()=>[p.item?.id,p.item?.archived],()=>{
  rows.value=[];
  dialog.value=null;
  load();
},{immediate:true});

function open(row = null) {
  error.value = '';
  note.value = '';
  file.value = null;
  shared.value = false;
  documentName.value = row?.document || '';
  dialog.value = {item:p.item.id, row};
}
function choose(e) {
  error.value = '';
  file.value = e.target.files[0] || null;
  if(!file.value) return;
  if(file.value.size > 15*1024*1024 || !file.value.size) error.value='請選擇不為空且不超過 15 MB 的檔案。';
  if(!documentName.value.trim()) documentName.value=file.value.name.replace(/\.[^.]+$/,'');
}
async function upload(item) {
  const metadata = {item_id:item,document:documentName.value.trim(),previous:previous.value,
    filename:file.value.name,note:note.value,shared:shared.value};
  const response = await fetch('/api/warehouse/files',{
    method:'POST',
    headers:{'X-Edu':'local','Content-Type':'application/octet-stream','X-Edu-File':encodeURIComponent(JSON.stringify(metadata))},
    body:file.value,
  });
  const result = await response.json().catch(()=>({}));
  if(!response.ok) throw new Error(result.message || '上傳失敗，請重新整理後再試。');
  return '已上傳第 '+result.version+' 版';
}
async function save() {
  if(saving.value || !dialog.value) return;
  const {item,row} = dialog.value;
  saving.value=true;
  error.value='';
  try {
    let message;
    if(row) {
      await p.api('warehouse/files/'+row.id+'/share','POST',{revision:row.revision,shared:!row.shared});
      message=row.shared?'已停止分享':'已分享至教學資源';
    } else {
      message=await upload(item);
    }
    p.toast(message);
    if(item===p.item?.id) {
      dialog.value=null;
      await load();
    }
  } catch(e) {
    if(item===p.item?.id) error.value=e.message;
  } finally {
    saving.value=false;
  }
}
async function download(row) {
  if(downloading.value) return;
  downloading.value=row.id;
  problem.value='';
  try {
    const response=await fetch('/api/warehouse/files/'+row.id);
    if(!response.ok) {
      const result=await response.json().catch(()=>({}));
      throw new Error(result.message || '無法下載，請重新整理後再試。');
    }
    const link=document.createElement('a');
    link.href=URL.createObjectURL(await response.blob());
    link.download=row.filename;
    link.click();
    setTimeout(()=> URL.revokeObjectURL(link.href), 30000);
  } catch(e) {
    problem.value=e.message;
  } finally {
    downloading.value=null;
  }
}
</script>

<template>
  <section v-if="item" class="attachments">
    <div class="file-bar">
      <h3><Paperclip/>附件與版本 <small>{{rows.length}}</small></h3>
      <div class="spacer"></div>
      <button type="button" class="file-link" :disabled="loading" aria-label="更新附件清單" @click="load"><RefreshCw/></button>
      <button v-if="canManage && !item.archived" type="button" class="btn" :disabled="loading || saving" @click="open()">
        <Upload/>上傳附件
      </button>
    </div>
    <p v-if="problem" role="alert" class="error">{{problem}}</p>
    <p v-else-if="!rows.length" class="file-meta">{{loading?'讀取中…':'尚未上傳附件。'}}</p>
    <article v-for="r in rows" :key="r.id" class="version">
      <div class="file-bar">
        <b>{{r.document}}</b>
        <span class="badge">第 {{r.version}} 版</span>
        <span v-if="r.shared && !item.archived" class="badge shared">教師可見</span>
        <span v-else class="file-meta">{{r.shared?'已停用，恢復後可見':'僅倉庫'}}</span>
      </div>
      <p class="file-meta">{{r.filename}} · {{size(r.size)}} · {{r.created.slice(0,10)}} · {{r.operator}}</p>
      <p v-if="r.note" class="file-note">{{r.note}}</p>
      <div class="file-bar">
        <button type="button" class="file-link" :disabled="!!downloading" @click="download(r)">
          <Download/>{{downloading===r.id?'下載中…':'下載'}}
        </button>
        <button v-if="canManage && item.kind!=='device' && (r.shared || !item.archived)" class="file-link" type="button"
          :disabled="loading || saving" @click="open(r)">{{r.shared?'停止分享':'分享給教師'}}</button>
      </div>
    </article>
    <BaseDialog v-if="dialog" :title="dialog.row ? (dialog.row.shared?'停止分享':'分享給教師') : '上傳附件'"
      :saving="saving" :error="error" @close="dialog=null" @submit="save">
      <p class="upload-info">{{item.title}} · {{item.code}} {{item.edition}}</p>
      <template v-if="dialog.row">
        <strong class="file-note">{{dialog.row.document}} · 第 {{dialog.row.version}} 版</strong>
        <p class="file-note">{{dialog.row.shared?'停止後，教師將無法再從教學資源下載此版本。已下載的副本會保留。':'所有任課教師和班主任可下載此版本。請核對試卷、答案及個人資料。'}}</p>
      </template>
      <template v-else>
        <label>選取檔案
          <input type="file" accept=".pdf,.jpg,.jpeg,.png,.docx,.pptx,.xlsx" required @change="choose"/>
        </label>
        <p class="file-meta">PDF、JPG、PNG、DOCX、PPTX 或 XLSX，每檔上限 15 MB。</p>
        <label>文件名稱
          <input v-model="documentName" list="warehouse-documents" maxlength="160" required placeholder="同名文件會自動新增版本"/>
        </label>
        <datalist id="warehouse-documents"><option v-for="d in documents" :key="d">{{d}}</option></datalist>
        <p class="file-meta">{{previous ? '將存為第 '+(previous+1)+' 版，保留之前的檔案。':'新文件將從第 1 版開始。'}}</p>
        <label>版本備註（僅倉庫）<textarea v-model="note" rows="2" maxlength="300" placeholder="例如修正第 3 題圖表"/></label>
        <label v-if="item.kind!=='device'" class="check"><input type="checkbox" v-model="shared"/>分享至教學資源，所有任課教師和班主任可下載</label>
        <p v-else class="file-meta">設備附件只限倉庫查閱。</p>
      </template>
      <p v-if="published && !dialog.row?.shared" class="upload-info">
        {{dialog.row || shared ? '將取代目前分享的第 '+published.version+' 版，倉庫仍可下載各版本。':'目前分享的第 '+published.version+' 版仍會保留在教學資源。'}}
      </p>
      <template #footer>
        <button type="button" class="btn" @click="dialog=null">取消</button>
        <button type="submit" class="btn primary" :disabled="saving || (!dialog.row && (!file?.size || file.size>15*1024*1024 || !documentName.trim()))">
          {{saving?'處理中…':dialog.row?(dialog.row.shared?'停止分享':'確認分享'):'確認上傳'}}
        </button>
      </template>
    </BaseDialog>
  </section>

  <PageTemplate v-else title="教學資源" description="下載倉庫已分享的教材、試卷和教學資料。">
    <template #actions>
      <button class="btn icon" :disabled="loading" aria-label="更新教學資源" @click="load"><RefreshCw/></button>
    </template>
    <div class="resource-tools">
      <label><Search/><input type="search" v-model="query" aria-label="搜尋教學資源" placeholder="搜尋文件、教材、版次或編號"/></label>
      <select v-model="kind" aria-label="資源類別"><option value="">全部類別</option><option v-for="(name,key) in kinds" :key="key" :value="key">{{name}}</option></select>
      <select v-model="subject" aria-label="資源科目"><option value="">全部科目</option><option v-for="s in subjects" :key="s">{{s}}</option></select>
      <span class="file-meta">共 {{filtered.length}} 份</span>
    </div>
    <div v-if="problem" role="alert" class="error">{{problem}}</div>
    <div v-if="!filtered.length && !problem" class="no-files paper">
      <FolderOpen/><b>{{loading?'讀取中…':rows.length?'沒有符合的資源':'尚無分享資源'}}</b>
      <button v-if="rows.length" class="file-link" @click="query=kind=subject=''">清除篩選</button>
    </div>
    <div class="library-grid">
      <article v-for="r in filtered" :key="r.id" class="resource paper">
        <div class="file-bar">
          <span class="category" :class="r.kind"><component :is="icons[r.kind]"/>{{kinds[r.kind]}}</span>
          <b>{{r.subject}}</b><div class="spacer"></div><small>第 {{r.version}} 版</small>
        </div>
        <h2>{{r.document}}</h2>
        <p class="file-note">{{[r.title,r.edition,r.code].filter(Boolean).join(' · ')}}</p>
        <div class="resource-bottom">
          <div class="file-meta">{{r.filename}}<br/>{{size(r.size)}} · {{r.created.slice(0,10)}}</div>
          <button class="btn" :disabled="!!downloading" @click="download(r)"><Download/>{{downloading===r.id?'下載中…':'下載'}}</button>
        </div>
      </article>
    </div>
  </PageTemplate>
</template>

<style scoped>
.attachments {margin-top:20px;padding-top:16px;border-top:1px solid var(--border-subtle);overflow-wrap:anywhere}
.file-bar,.resource-tools,.resource-bottom,.file-bar h3,.category,.resource-tools label {display:flex;align-items:center;gap:9px}
.file-bar,.resource-tools {flex-wrap:wrap}
.file-bar {font-size:14px}
.file-bar h3 {font-size:16px;margin:0}
.file-bar small {font-size:13px;color:var(--text-muted);font-weight:400}
.file-bar .btn {height:33px;font-size:13px;padding:0 11px}
.file-link {font-size:13px;color:var(--brand);min-height:32px;gap:5px}
.file-link:hover {text-decoration:underline}
.file-link + .file-link {margin-left:10px}
.version {padding:14px 0 8px}
.version+.version {border-top:1px solid var(--border-subtle)}
.file-meta,.file-note,.upload-info {font-size:13px;color:var(--text-muted);line-height:1.6;overflow-wrap:anywhere;margin:0}
.attachments>.file-meta,.version p {margin:7px 0}
.file-note {white-space:pre-line;color:var(--text-secondary)}
.upload-info {background:var(--brand-bg);color:var(--info);padding:11px;border-radius:9px}
.badge,.category {background:var(--bg-track);color:var(--text-secondary);font-size:12px;border-radius:6px;padding:3px 8px}
.shared,.category.material {color:var(--success);background:var(--success-bg)}
.category.book {color:var(--info);background:var(--brand-bg)}
.category.exam {color:var(--draft);background:var(--draft-bg)}
.category {font-size:13px;padding:6px 9px}
.resource-tools {gap:10px}
.resource-tools label,.resource-tools select {background:white;border:1px solid var(--border-strong);border-radius:9px;padding:0 12px;min-height:39px;font-size:13px;max-width:100%}
.resource-tools label {width:min(100%,340px);color:var(--text-muted)}
.resource-tools label:focus-within {outline:2px solid var(--focus-ring)}
.resource-tools input {width:100%;min-width:0;border:none;outline:none}
.library-grid {display:grid;grid-template-columns:repeat(auto-fill,minmax(min(310px,100%),1fr));gap:16px}
.resource {padding:20px;display:flex;flex-direction:column;min-width:0;overflow-wrap:anywhere}
.resource h2 {font-size:18px;margin:16px 0 6px;line-height:1.45}
.resource .file-note {padding-bottom:16px}
.resource-bottom {border-top:1px solid var(--border-subtle);padding-top:14px;margin-top:auto;justify-content:space-between}
.resource-bottom .btn {color:var(--brand);flex:none}
.no-files {min-height:200px;display:grid;place-content:center;justify-items:center;gap:12px;color:var(--text-muted);font-size:14px}
.no-files svg {width:30px;height:30px}
@media(max-width:580px){.resource-tools label{width:100%}.resource-tools select{flex:1 1 90px;min-width:0}.resource{padding:16px}}
</style>
