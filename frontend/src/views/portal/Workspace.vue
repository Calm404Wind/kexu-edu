<script setup>
import { ref, computed } from 'vue';
import { ArrowUpRight, RefreshCw, Globe, BookOpenCheck, ClipboardList, Calculator, Files, CalendarDays,
  BookMarked, ScanLine, Info, MessagesSquare, SquareLibrary } from 'lucide-vue-next';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import HomeView from './HomeView.vue';
import RoomsView from './RoomsView.vue';
const props = defineProps(['workspace','navigation','api','user','db','toast','week','routeTab','tasks','page','busy']);
const emit = defineEmits(['go','refresh','detail','changed','devices']);
const localSite = import.meta.env.VITE_PORTAL_PREVIEW === '1';
const icons = { calculator: Calculator, checklist: ClipboardList, plan: Files, programs: BookOpenCheck,
  community: MessagesSquare, calendar: CalendarDays, website: Globe, questions: BookMarked, cards: ScanLine, 'cards-guide': SquareLibrary };
const tools = computed(() => props.workspace.tools.map(t => ({ ...t, key:'tool-'+t.id, icon: icons[t.id] || Files })));
const titles = {
  admissions:['招生工具','查看接待核對單及測算範本。實際諮詢與報讀記錄請到「招生接待」辦理。'],
  publicity:['官網與社區','查看官網班型，前往獨立的內容管理和排期工具。'],
  research:['教研工具','查看題庫試跑規格，或使用樣卡練習課堂答題。'],
};
const saving = ref(false), error = ref(''), editing = ref(null);
async function save() {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    const school = await props.api('portal/school','PUT',editing.value);
    emit('changed',{school});
    editing.value = null;
    props.toast('已更新機構資料和校內公告');
  } catch(e) { error.value = e.message; }
  finally { saving.value = false; }
}
defineExpose({ changedView: () => !saving.value && (!editing.value || window.confirm('放棄未儲存的機構設定？')) });
</script>
<template>
  <HomeView v-if="page === 'home'" v-bind="props" :tools="tools" @go="(...args) => emit('go',...args)"
    @refresh="emit('refresh')" @changed="emit('changed',$event)" @detail="emit('detail',$event)"/>
  <RoomsView v-else-if="page === 'rooms'" :api="api" :user="user" @edit="emit('go','data','room')" @devices="room=>emit('devices',room)" />
  <PageTemplate v-else-if="page === 'school'" title="機構設定" description="職員工作台共用的資料，不會更改歷屆班級、合同或官網內容。">
    <form class="schoolform setting" @submit.prevent="save">
      <template v-if="editing">
        <label>機構名稱<input required maxlength="40" v-model.trim="editing.name"/></label>
        <label>學年<input maxlength="24" placeholder="例如 2026–2027" v-model.trim="editing.school_year"/></label>
        <label>學期<input maxlength="24" v-model.trim="editing.term"/></label>
        <label>校內公告<textarea maxlength="180" rows="4" placeholder="所有職員可見，請勿填寫個人資料" v-model.trim="editing.notice"/></label>
        <div class="error" role="alert" v-if="error">{{ error }}</div>
        <div class="rack"><button class="btn primary" :disabled="saving">儲存設定</button>
          <button type="button" class="btn" :disabled="saving" @click="editing = null; error = ''; emit('refresh')">取消</button>
        </div>
      </template>
      <template v-else>
        <div class="field" v-for="(label,key) in {name:'機構名稱',school_year:'學年',term:'學期',notice:'校內公告'}" :key="key">
          <span>{{ label }}</span><strong>{{ workspace.school[key] || '未設定' }}</strong>
        </div>
        <div><button type="button" class="btn primary" :disabled="busy" @click.prevent="editing = {...workspace.school}">編輯機構資料</button></div>
      </template>
    </form>
  </PageTemplate>
  <PageTemplate v-else :title="titles[page][0]" :description="titles[page][1]">
    <template #actions><button class="btn" @click="emit('refresh')" :disabled="busy"><RefreshCw/>重新整理</button></template>
    <div class="tools">
      <section v-if="localSite && page==='publicity'">
        <div class="tile"><Globe/></div>
        <h3>浩博教育官網 · 本機試用</h3>
        <p>家長提交諮詢後，招生接待會收到留言。測試時請使用虛構姓名和電話。</p>
        <a href="/family/" target="_blank" rel="noopener noreferrer">瀏覽官網<ArrowUpRight/></a>
        <a href="/family/consult.html" target="_blank" rel="noopener noreferrer">打開家長諮詢單<ArrowUpRight/></a>
        <button class="btn primary" @click="emit('go','campaign','links')">建立宣傳連結</button>
      </section>
      <section v-for="tool in tools.filter(t => t.group === page)" :key="tool.key">
        <div class="tile"><component :is="tool.icon"/></div>
        <h3>{{ tool.title }}</h3>
        <p>{{ tool.description }}</p>
        <a v-if="tool.available" :href="tool.href" rel="noopener noreferrer" target="_blank">
          {{ tool.external ? '前往獨立系統' : '開啟工具' }}<ArrowUpRight/>
        </a>
        <span v-else><Info/>暫未連接</span>
      </section>
    </div>
  </PageTemplate>
</template>
<style scoped>
.tools {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:16px;max-width:1200px}
.tools section,.setting {border:1px solid var(--border-subtle);border-radius:16px;background:white;padding:24px;display:flex;flex-direction:column;gap:14px;box-shadow:var(--shadow-card)}
.tools section {max-width:510px}
.tile {width:46px;height:46px;background:var(--brand-bg);color:var(--brand);border-radius:13px;display:grid;place-items:center}
.tile svg {width:24px;height:24px}
.tools p {margin:0 0 12px;color:var(--text-muted);line-height:1.8;flex:1}
.tools a, .tools span {display:flex;align-items:center;gap:7px;color:var(--brand);font-weight:600;text-decoration:none;min-height:36px}
.tools a:hover {text-decoration:underline}
.tools span {color:var(--warning)}
.setting {max-width:680px;gap:22px}
.field {display:grid;grid-template-columns:94px 1fr;gap:10px;color:var(--text-muted)}
.field strong {color:var(--text-primary);white-space:pre-wrap;overflow-wrap:anywhere}
</style>
