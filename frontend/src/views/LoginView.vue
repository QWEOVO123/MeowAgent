<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Eye, EyeOff } from '@lucide/vue'
import { useAuth } from '../stores/auth'
import LoginCat from '../components/LoginCat.vue'
const local = ['localhost', '127.0.0.1'].includes(window.location.hostname)
const hour = ref(new Date().getHours())
const greeting = computed(() => {
  if (hour.value < 5) return '夜深了'
  if (hour.value < 9) return '早上好'
  if (hour.value < 11) return '上午好'
  if (hour.value < 14) return '中午好'
  if (hour.value < 18) return '下午好'
  return '晚上好'
})
const timer = window.setInterval(() => {
  hour.value = new Date().getHours()
}, 60000)
onUnmounted(() => window.clearInterval(timer))
const auth = useAuth(),
  router = useRouter()
const username = ref(''),
  password = ref(''),
  visible = ref(false),
  busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await auth.login(username.value.trim(), password.value)
    password.value = ''
    await router.replace('/chat')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '暂时无法登录'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-story">
      <div class="brand">
        <span class="brand-mark"><i /><i /><i /><i /></span>
        <span class="brand-name">MeowAgent</span>
      </div>
      <div class="login-story-body">
        <span class="eyebrow">{{ local ? '本机运行' : '远程运行' }}</span>
        <h1>{{ greeting }}，喵。</h1>
        <LoginCat />
      </div>
      <div class="login-foot">MeowAgent</div>
    </section>
    <section class="login-form-side">
      <div class="login-form-wrap">
        <h2>登录</h2>
        <form @submit.prevent="submit">
          <label for="username">账户</label>
          <input
            id="username"
            v-model="username"
            class="text-input"
            autocomplete="username"
            placeholder="账户名称"
            maxlength="32"
            required
            autofocus
          />
          <label for="password">密码</label>
          <div class="password-input">
            <input
              id="password"
              v-model="password"
              :type="visible ? 'text' : 'password'"
              class="text-input"
              autocomplete="current-password"
              placeholder="登录密码"
              maxlength="128"
              required
            />
            <button
              type="button"
              class="icon-button"
              :aria-label="visible ? '隐藏密码' : '显示密码'"
              @click="visible = !visible"
            >
              <EyeOff v-if="visible" :size="15" /><Eye v-else :size="15" />
            </button>
          </div>
          <div v-if="error" class="error-banner" role="alert">{{ error }}</div>
          <button type="submit" class="primary-button login-submit" :disabled="busy">
            {{ busy ? '正在验证…' : '进入工作台' }}
          </button>
        </form>
        <div class="login-note">
          <p>登录后可在「设置与工具 → 账户安全」修改用户名和密码。</p>
          <details>
            <summary>创建账户或重置密码</summary>
            <p>在运行 MeowAgent 的电脑上，打开项目目录的终端。将示例中的 tiger 换成账户名。</p>
            <p>创建账户</p>
            <code>uv run meowagent-user create --username tiger</code>
            <p>重置密码</p>
            <code>uv run meowagent-user reset-password --username tiger</code>
            <p>按提示输入两次密码，至少 12 个字符。输入时不会显示。没有服务器权限请联系管理员。</p>
          </details>
        </div>
      </div>
    </section>
  </div>
</template>
