<script setup>
import { ref, computed, reactive } from 'vue';
import { ArrowRight, ShieldCheck, CalendarDays, UsersRound, BookOpenCheck } from 'lucide-vue-next';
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
        <div class="brand">
          <span class="mark"><i></i><i></i><i></i></span>課序
          <small>{{ official ? '正式校務庫' : '試排資料庫' }}</small>
        </div>
        <div class="big">校內教務工作台</div>
        <div class="slogan">{{ lan ? '校內網絡 · HTTPS' : '本機工作站' }}　/　V1.6</div>
        <div class="art" aria-hidden="true">
          <div class="tile"><CalendarDays />每週課表</div>
          <div class="grid"><b v-for="i in 25" :key="i"></b></div>
          <div class="chip"><BookOpenCheck />考勤與實授</div>
        </div>
      </div>
      <form class="schoolform" @submit.prevent="submit">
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
        <div v-if="!official && setup" class="trialtip">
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
</template>
<style scoped>
.trialtip {
  color: var(--warning);
  font-size: 13px;
}
.gate {
  display: grid;
  place-items: center;
  min-height: 100svh;
  background: linear-gradient(130deg, var(--brand-bg), var(--bg-subtle));
  padding: 32px 15px;
}
.entrance {
  width: min(940px, 100%);
  display: grid;
  grid-template-columns: 1fr 1.08fr;
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: var(--bg-surface);
  box-shadow: var(--shadow-cover);
  border: 1px solid var(--border-subtle);
}
.cover {
  background: linear-gradient(158deg, var(--cover-start), var(--cover-end) 85%);
  padding: 30px 46px;
  color: var(--text-inverse);
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  overflow: hidden;
}
.cover .brand,
.brand small {
  color: var(--text-inverse);
  padding-left: 0;
}
.mark {
  background: var(--glass-strong);
}
.brand small {
  padding-left: 9px;
}
.big {
  font-size: 32px;
  letter-spacing: 1px;
  font-weight: 700;
  margin-top: 30px;
}
.slogan {
  color: var(--cover-fg);
  margin: 8px 0 36px;
}
.art {
  position: relative;
  border: 1px solid var(--glass-strong);
  border-radius: var(--radius-lg);
  padding: 18px;
  background: var(--glass);
  max-width: 290px;
  margin-bottom: 56px;
}
.tile,
.chip,
small {
  display: flex;
  align-items: center;
  gap: 8px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 7px;
  margin-top: 16px;
}
.grid b {
  height: 21px;
  background: var(--glass);
  border-radius: var(--radius-sm);
}
.grid b:nth-child(4n + 1) {
  background: var(--cover-blue);
}
.grid b:nth-child(7n + 2) {
  background: var(--cover-green);
}
.grid b:nth-child(6n) {
  background: var(--cover-gold);
}
.chip {
  position: absolute;
  right: -24px;
  bottom: -20px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  color: var(--info);
  font-weight: bold;
  box-shadow: var(--shadow-float);
  padding: 13px 20px;
}
.schoolform {
  padding: 50px clamp(26px, 4vw, 60px);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 15px;
}
p,
small {
  color: var(--text-muted);
}
p {
  line-height: 1.8;
}
.btn {
  height: 45px;
  margin-top: 4px;
}
small {
  justify-content: center;
  font-size: 12px;
}
@media (max-width: 750px) {
  .gate {
    padding: 12px;
  }
  .entrance {
    display: block;
    max-width: 480px;
  }
  .art,
  .big,
  .slogan {
    display: none;
  }
  .cover {
    padding: 0 24px;
  }
  .schoolform {
    padding: 26px 24px;
  }
  .brand {
    min-height: 0;
    height: 64px;
  }
}
</style>
