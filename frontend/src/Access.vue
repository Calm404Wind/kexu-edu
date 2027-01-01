<script setup>
const preview = import.meta.env.VITE_FORMS_PREVIEW === '1';
import { ref, computed, reactive } from 'vue';
import { ArrowRight, ShieldCheck, GraduationCap, UsersRound, ClipboardList,
  Contact, Package, Megaphone, Wallet, School, CheckCircle2, FlaskConical } from 'lucide-vue-next';
import CampusScene from './components/layout/CampusScene.vue';
import { roles } from './config/navigation.js';
const portalPreview = import.meta.env.VITE_PORTAL_PREVIEW === '1';
const demoRoles = { admin: ShieldCheck, director: School, academic: ClipboardList,
  mentor: UsersRound, teacher: GraduationCap, finance: Wallet, reception: Contact, store: Package, editor: Megaphone };
const demo = ref(portalPreview);
const selected = ref('admin');
async function tryRole() {
  if (busy.value) return;
  busy.value = true;
  error.value = '';
  try { emit('enter', await props.api('portal/try', 'POST', { role: selected.value })); }
  catch (e) { error.value = e.message; }
  finally { busy.value = false; }
}
const props = defineProps(['api', 'setup', 'user', 'lan', 'official']);
const emit = defineEmits(['enter', 'back', 'logout']);
const data = reactive({ username: '', display_name: '', password: '', old: '' });
const again = ref(''),
  error = ref(''),
  busy = ref(false);
const action = computed(() => (props.user ? 'password' : props.setup ? 'setup' : 'login'));
const title = computed(
  () => ({ password: '更換密碼', setup: '建立首位管理員', login: '職員登入' })[action.value],
);
async function submit() {
  if (busy.value) return;
  error.value = '';
  if (action.value !== 'login' && data.password !== again.value) {
    error.value = '兩次輸入的新密碼不同。';
    return;
  }
  try {
    busy.value = true;
    emit('enter', await props.api('auth/' + action.value, 'POST', data));
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="gate">
    <div class="entrance">
      <div class="cover">
        <div class="brand"><span class="mark"><i></i><i></i><i></i></span>課序 <small>V2.0</small></div>
        <div class="cover-copy">
          <div class="campus">{{ portalPreview ? '浩博教育' : '課序' }}</div>
          <div class="big">校務管理平台</div>
        </div>
        <CampusScene class="art" />
      </div>
      <div class="access-panel">
        <div class="mode"><FlaskConical v-if="portalPreview || preview"/><ShieldCheck v-else/>
          {{ portalPreview ? '本機獨立測試庫' : preview ? '表格與工資測試庫' : official ? '正式校務庫' : '試排資料庫' }}
        </div>
        <div class="login-switch" v-if="portalPreview && action === 'login'">
          <button type="button" :aria-pressed="demo" @click="demo = true; error = ''">職務試用</button>
          <button type="button" :aria-pressed="!demo" @click="demo = false; error = ''">帳號登入</button>
        </div>
        <form v-if="demo && action === 'login'" class="trial-login" @submit.prevent="tryRole">
          <h1>選擇試用職務</h1>
          <p>使用虛構資料試用，登出後可切換職務。</p>
          <div class="demo-roles" role="group" aria-label="試用職務">
            <button v-for="(icon,role) of demoRoles" :key="role" type="button" :aria-pressed="selected === role"
              @click="selected = role; error = ''" :disabled="busy">
              <component :is="icon" />{{ roles[role] }}
              <CheckCircle2 v-if="selected === role" class="selected"/>
            </button>
          </div>
          <div class="error" role="alert" v-if="error">{{ error }}</div>
          <button class="btn primary" :disabled="busy">{{ busy ? '正在登入…' : '進入工作台' }} <ArrowRight/></button>
        </form>
      <form v-else class="schoolform" @submit.prevent="submit">
        <h1>{{ title }}</h1>
        <p>
          {{
            user
              ? user.must_change
                ? '首次登入須更換臨時密碼。'
                : '更換後其他裝置將自動登出。'
              : setup
                ? '本庫只需設定一次。之後可在「帳號與備份」建立職員帳號。'
                : '使用機構提供的個人帳號登入。'
          }}
        </p>
        <label v-if="setup"
          >管理員姓名<input v-model.trim="data.display_name" placeholder="顯示名稱" maxlength="40" required
        /></label>
        <label v-if="!user"
          >登入帳號<input
            v-model.trim="data.username"
            autocomplete="username"
            placeholder="至少 3 字，例如 admin"
            minlength="3"
            maxlength="40"
            required
        /></label>
        <label v-else
          >目前密碼<input type="password" required autocomplete="current-password" v-model="data.old"
        /></label>
        <label
          >{{ user ? '新密碼' : '密碼'
          }}<input
            type="password"
            v-model="data.password"
            :autocomplete="action === 'login' ? 'current-password' : 'new-password'"
            :placeholder="action === 'login' ? '請輸入密碼' : '至少 12 字'"
            :minlength="action === 'login' ? 1 : 12"
            maxlength="128"
            required
        /></label>
        <label v-if="action !== 'login'"
          >再次輸入密碼<input type="password" autocomplete="new-password" required v-model="again"
        /></label>
          <div v-if="preview || portalPreview" class="trialtip">本機獨立測試庫，請使用測試帳號。資料不會寫入正式校務庫。</div>
          <div v-else-if="!official && setup" class="trialtip">
          此庫保留 Excel 試排資料。正式使用請停止本站，再開啟 School.cmd。
        </div>
        <div class="error" role="alert" v-if="error">{{ error }}</div>
        <button class="btn primary" :disabled="busy">
          {{ busy ? '處理中…' : setup ? '建立並進入系統' : user ? '儲存新密碼' : '登入' }} <ArrowRight />
        </button>
        <button type="button" class="text" v-if="user" @click="emit(user.must_change ? 'logout' : 'back')">
          {{ user.must_change ? '登出' : '返回工作台' }}
        </button>
        <small><ShieldCheck />僅供獲授權職員使用</small>
      </form>
      </div>
    </div>
  </div>
</template>
<style scoped>
.gate {min-height:100svh;display:grid;place-items:center;padding:36px 20px;background:radial-gradient(ellipse at 16% 6%, #dfeaff, transparent 65%),linear-gradient(140deg,#f1f6ff,#f6f9fe)}
.entrance {display:grid;grid-template-columns:1fr 1.1fr;width:min(1010px,100%);min-height:586px;overflow:hidden;border-radius:24px;background:white;box-shadow:0 22px 76px #23488719,0 3px 10px #2449760a}
.cover {background:linear-gradient(#c2ddff,#e2f1ff 60%,#f9f5df);position:relative;isolation:isolate;overflow:hidden;padding:40px 42px}
.cover .brand {padding:0;min-height:0;height:36px;color:#193c73}
.brand small {border:0;font-weight:650;letter-spacing:.3px;border-radius:6px;background:#ffffff80;padding:4px 8px;color:#2d5591}
.cover-copy {margin-top:clamp(36px,6vh,75px);color:#173665;position:relative;z-index:1}
.campus {font-weight:600;font-size:19px;letter-spacing:3px}
.big {font-size:clamp(32px,3vw,44px);font-weight:750;letter-spacing:.06em;margin-top:4px}
.cover .art {position:absolute;bottom:0;left:50%;width:120%;transform:translateX(-50%)}
.access-panel {display:flex;flex-direction:column;justify-content:center;padding:38px clamp(30px,4.2vw,62px);min-width:0}
.mode {font-size:13px;color:var(--text-muted);display:flex;align-items:center;gap:7px;margin-bottom:22px}
.mode svg {color:var(--brand)}
.login-switch {display:flex;border-radius:10px;background:var(--bg-muted);padding:4px;margin-bottom:23px}
.login-switch button {flex:1;min-height:34px;font-weight:600;border-radius:7px;color:var(--text-muted)}
.login-switch button[aria-pressed=true] {background:white;color:var(--brand);box-shadow:0 1px 5px #14397615}
.schoolform {display:flex;flex-direction:column;gap:15px}
h1 {font-size:25px;letter-spacing:.04em}
.trial-login p {margin:6px 0 20px;color:var(--text-muted);font-size:13px}
.demo-roles {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-bottom:20px}
.demo-roles button {min-height:74px;border:1px solid var(--border-subtle);position:relative;border-radius:11px;color:var(--text-secondary);font-size:13px;font-weight:600;flex-direction:column;gap:6px}
.demo-roles button svg {width:21px;height:21px;stroke-width:1.7}
.demo-roles button:hover {border-color:var(--brand-border);background:var(--bg-subtle)}
.demo-roles button[aria-pressed=true] {background:var(--brand-bg);color:var(--brand-hover);border-color:var(--brand)}
.demo-roles button .selected {position:absolute;top:6px;right:6px;width:14px;height:14px;fill:var(--brand);stroke:white}
.btn.primary {width:100%;height:46px;font-size:15px}
.schoolform small {display:flex;gap:8px;justify-content:center;color:var(--text-muted);font-size:12px}
.trialtip {font-size:13px;color:var(--warning)}
.error {margin-bottom:10px}
@media(max-width:780px) {
  .gate {padding:16px 12px}
  .entrance {display:block;max-width:480px;min-height:0;border-radius:17px}
  .cover {height:113px;padding:17px 24px}
  .cover .art {width:210px;right:-28px;left:auto;transform:none}
  .cover-copy {margin-top:8px}
  .campus {display:none}
  .big {font-size:19px}
  .access-panel {padding:20px 22px 26px}
  .login-switch,.mode {margin-bottom:14px}
  .demo-roles {gap:7px}
  .demo-roles button {font-size:12.5px;min-height:70px}
  .demo-roles button .selected {width:12px;right:3px}
  h1 {font-size:22px}
}
</style>
