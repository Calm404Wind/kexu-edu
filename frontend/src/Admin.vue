<script setup>
import BaseDialog from './components/BaseDialog.vue';
import { ref, onMounted } from 'vue';
import { DatabaseBackup, UserRoundPlus, ShieldCheck } from 'lucide-vue-next';
const p = defineProps(['user', 'api', 'db', 'toast', 'roles', 'official']);
const accounts = ref([]),
  backups = ref([]),
  f = ref(null),
  error = ref(''),
  busy = ref(false);
async function load() {
  try {
    [accounts.value, backups.value] = await Promise.all([p.api('auth/accounts'), p.api('backup')]);
  } catch (e) {
    error.value = e.message;
  }
}
async function act(backup = false) {
  if (busy.value) return;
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
  if (!busy.value) {
    f.value = null;
    error.value = '';
  }
}
defineExpose({ changedView: () => !busy.value });
onMounted(load);
</script>
<template>
  <div class="roster-panel">
    <div class="rack">
      <h3>職員帳號</h3>
      <div class="spacer"></div>
      <button
        class="btn primary"
        @click="
          f = { role: 'academic', active: true };
          error = '';
        "
      >
        <UserRoundPlus />新增職員
      </button>
    </div>
    <p>請為每位職員建立獨立帳號。調整職務、停用或重設密碼會登出該帳號。教師及班主任須指定對應的資料範圍。</p>
    <div class="error" v-if="error && !f">{{ error }}</div>
    <div class="scroll">
      <table class="records">
        <thead>
          <tr>
            <th>姓名</th>
            <th>登入帳號</th>
            <th>角色</th>
            <th>指定範圍</th>
            <th>狀態</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="x in accounts" :key="x.id">
            <td>{{ x.display_name }}</td>
            <td>{{ x.username }}</td>
            <td>{{ roles[x.role] }}</td>
            <td>{{ x.teacher || x.group || '—' }}</td>
            <td>{{ !x.active ? '已停用' : x.must_change ? '待改密碼' : '使用中' }}</td>
            <td>
              <button
                class="text"
                v-if="user.id !== x.id"
                @click="
                  f = { ...x };
                  error = '';
                "
              >
                管理</button
              ><span v-else>本人</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
  <div class="roster-panel">
    <div class="rack">
      <h3>主機備份</h3>
      <div class="spacer"></div>
      <button class="btn" @click="act(true)" :disabled="busy">
        <DatabaseBackup />{{ busy ? '處理中…' : '立即備份' }}
      </button>
    </div>
    <p>
      本機服務運行期間每天自動建立一次。最近 20 份檔案存放在主機的 %LOCALAPPDATA%\EduTimetableDev\backups<span
        v-if="official"
        >\school</span
      >。備份含敏感資料，請另行加密保存異機副本。
    </p>
    <div class="rack" v-for="x in backups">
      <span>{{ x.name }}</span
      ><small>{{ Math.ceil(x.size / 1024) }} KB</small>
    </div>
  </div>
  <BaseDialog
    v-if="f"
    :title="f.id ? '管理職員' : '新增職員'"
    :busy="busy"
    body-class="schoolform"
    @close="close"
    @submit="act()"
  >
    <label
      >登入帳號<input v-model.trim="f.username" minlength="3" maxlength="40" required :disabled="!!f.id"
    /></label>
    <label>姓名<input v-model.trim="f.display_name" maxlength="40" required /></label>
    <label
      >職務<select v-model="f.role">
        <option v-for="(n, k) in roles" :value="k">{{ n }}</option>
      </select></label
    >
    <label v-if="f.role === 'teacher'"
      >教師<select v-model="f.teacher" required>
        <option v-for="n in db.resources.teacher">{{ n }}</option>
      </select></label
    >
    <label v-if="f.role === 'mentor'"
      >班級<select v-model="f.group" required>
        <option v-for="n in db.resources.group">{{ n }}</option>
      </select></label
    >
    <label
      >{{ f.id ? '重設密碼（留空即保留）' : '臨時密碼'
      }}<input
        type="password"
        autocomplete="new-password"
        :required="!f.id"
        v-model="f.password"
        placeholder="至少 12 字，首次登入必須更換"
        minlength="12"
        maxlength="128"
    /></label>
    <label
      >狀態<select v-model="f.active">
        <option :value="true">啟用</option>
        <option :value="false">停用</option>
      </select></label
    >
    <div class="error" v-if="error">{{ error }}</div>
    <template #footer>
      <button type="button" class="btn" @click="close" :disabled="busy">取消</button
      ><button class="btn primary" :disabled="busy"><ShieldCheck />儲存帳號</button>
    </template></BaseDialog
  >
</template>
