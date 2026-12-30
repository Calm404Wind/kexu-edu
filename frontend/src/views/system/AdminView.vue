<script setup>
import { computed, ref, onMounted } from 'vue';
import { DatabaseBackup, RefreshCw, UserRoundPlus, ShieldCheck, Users } from 'lucide-vue-next';
import BaseDialog from '../../components/layout/BaseDialog.vue';
import PageTemplate from '../../components/layout/PageTemplate.vue';
import DataTableCard from '../../components/layout/DataTableCard.vue';
import DataToolbar from '../../components/layout/DataToolbar.vue';
import EmptyState from '../../components/layout/EmptyState.vue';

const p = defineProps(['user', 'api', 'db', 'toast', 'roles', 'official']);
const accounts = ref([]);
const backups = ref([]);
const f = ref(null);
const error = ref('');
const busy = ref(false);
const loading = ref(false);
const search = ref('');
const roleFilter = ref('');
const filteredAccounts = computed(() => {
  const key = search.value.trim().toLowerCase();
  return accounts.value.filter(
    (x) =>
      (!roleFilter.value || x.role === roleFilter.value) &&
      [x.display_name, x.username, x.teacher, x.group].join(' ').toLowerCase().includes(key),
  );
});
const filters = computed(() =>
  roleFilter.value
    ? [
        {
          label: p.roles[roleFilter.value],
          clear: () => {
            roleFilter.value = '';
          },
        },
      ]
    : [],
);
async function load() {
  if (loading.value || p.user.role !== 'admin') return;
  loading.value = true;
  error.value = '';
  try {
    [accounts.value, backups.value] = await Promise.all([p.api('auth/accounts'), p.api('backup')]);
  } catch (e) {
    error.value = e.message;
  } finally {
    loading.value = false;
  }
}
function openAccount(account) {
  if (busy.value || loading.value || account?.id === p.user.id) return;
  error.value = '';
  f.value = account ? { ...account } : { role: 'academic', active: true };
}
async function act(backup = false) {
  if (busy.value || loading.value || p.user.role !== 'admin') return;
  busy.value = true;
  error.value = '';
  try {
    await p.api(backup ? 'backup' : 'auth/accounts', 'POST', backup ? {} : f.value);
    if (!backup) f.value = null;
    p.toast(backup ? '已建立主機備份' : '已儲存帳號');
    await load();
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
function close() {
  if (busy.value) return;
  f.value = null;
  error.value = '';
}
defineExpose({ changedView: () => !busy.value });
onMounted(load);
</script>

<template>
  <PageTemplate
    v-if="user.role === 'admin'"
    title="帳號與備份"
    description="每位職員使用獨立帳號。更改職務、停用或重設密碼後，該帳號會自動登出。"
    :aria-busy="busy || loading"
  >
    <template #actions>
      <button class="btn primary" :disabled="busy || loading" @click="openAccount()">
        <UserRoundPlus />新增職員
      </button>
    </template>

    <p v-if="error && !f" class="error" role="alert">{{ error }}</p>
    <DataToolbar
      v-model:search="search"
      :count="filteredAccounts.length"
      :filters="filters"
      :disabled="busy || loading"
      placeholder="搜尋姓名、帳號或指定範圍"
    >
      <select v-model="roleFilter" aria-label="職務篩選" :disabled="busy || loading">
        <option value="">所有職務</option>
        <option v-for="(name, key) in roles" :key="key" :value="key">{{ name }}</option>
      </select>
      <template #actions>
        <button class="btn" :disabled="busy || loading" @click="load"><RefreshCw />重新整理</button>
      </template>
    </DataToolbar>
    <DataTableCard :empty="!filteredAccounts.length" sticky-first-col>
      <template #header>
        <h3>職員帳號</h3>
        <span>教師及班主任須指定對應的資料範圍。</span>
      </template>
      <template #empty>
        <EmptyState
          :icon="Users"
          :title="loading ? '正在讀取職員帳號…' : '找不到符合條件的職員'"
          :description="loading ? '' : '請調整搜尋條件或職務篩選。'"
        />
      </template>
      <table class="records" aria-label="職員帳號">
        <thead>
          <tr>
            <th>姓名</th>
            <th>登入帳號</th>
            <th>職務</th>
            <th>指定範圍</th>
            <th>狀態</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in filteredAccounts" :key="x.id">
            <td>{{ x.display_name }}</td>
            <td>{{ x.username }}</td>
            <td>{{ roles[x.role] }}</td>
            <td>{{ x.teacher || x.group || '—' }}</td>
            <td>{{ !x.active ? '已停用' : x.must_change ? '待改密碼' : '使用中' }}</td>
            <td>
              <button
                v-if="user.id !== x.id"
                class="text"
                :aria-label="'管理職員 ' + x.display_name"
                :disabled="busy || loading"
                @click="openAccount(x)"
              >
                管理
              </button>
              <span v-else>本人</span>
            </td>
          </tr>
        </tbody>
      </table>
    </DataTableCard>

    <DataTableCard :empty="!backups.length">
      <template #header>
        <h3>主機備份</h3>
        <button class="btn" @click="act(true)" :disabled="busy || loading">
          <DatabaseBackup />{{ busy && !f ? '處理中…' : '立即備份' }}
        </button>
      </template>
      <template #empty>
        <EmptyState :icon="DatabaseBackup" :title="loading ? '正在讀取備份…' : '暫無主機備份'" />
      </template>
      <table class="records" aria-label="主機備份">
        <thead>
          <tr>
            <th>備份檔案</th>
            <th>大小</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in backups" :key="x.name">
            <td>{{ x.name }}</td>
            <td>{{ Math.ceil(x.size / 1024) }} KB</td>
          </tr>
        </tbody>
      </table>
      <template #footer>
        <span class="backup-note">
          本機服務運行期間每天自動備份一次。最近 20 份檔案存放在主機的
          <code>%LOCALAPPDATA%\EduTimetableDev\backups<span v-if="official">\school</span></code
          >。 備份含敏感資料，請另行加密並保存異機副本。
        </span>
      </template>
    </DataTableCard>

    <BaseDialog
      v-if="f"
      :title="f.id ? '管理職員' : '新增職員'"
      :busy="busy"
      :error="error"
      body-class="schoolform"
      @close="close"
      @submit="act()"
    >
      <div class="form-grid-2">
        <label
          >登入帳號
          <input v-model.trim="f.username" minlength="3" maxlength="40" required :disabled="!!f.id" />
        </label>
        <label>姓名<input v-model.trim="f.display_name" maxlength="40" required /></label>
        <label
          >職務
          <select v-model="f.role">
            <option v-for="(n, k) in roles" :key="k" :value="k">{{ n }}</option>
          </select>
        </label>
        <label
          >狀態
          <select v-model="f.active">
            <option :value="true">啟用</option>
            <option :value="false">停用</option>
          </select>
        </label>
      </div>
      <label v-if="f.role === 'teacher'"
        >教師
        <select v-model="f.teacher" required>
          <option v-for="n in db.resources.teacher" :key="n">{{ n }}</option>
        </select>
      </label>
      <label v-if="f.role === 'mentor'"
        >班級
        <select v-model="f.group" required>
          <option v-for="n in db.resources.group" :key="n">{{ n }}</option>
        </select>
      </label>
      <label
        >{{ f.id ? '重設密碼（留空即保留）' : '臨時密碼' }}
        <input
          type="password"
          autocomplete="new-password"
          :required="!f.id"
          v-model="f.password"
          placeholder="至少 12 字，首次登入必須更換"
          minlength="12"
          maxlength="128"
        />
      </label>
      <template #footer>
        <button type="button" class="btn" @click="close" :disabled="busy">取消</button>
        <button type="submit" class="btn primary" :disabled="busy"><ShieldCheck />儲存帳號</button>
      </template>
    </BaseDialog>
  </PageTemplate>
</template>

<style scoped>
.backup-note {
  overflow-wrap: anywhere;
  color: var(--text-secondary);
}
</style>
