<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useChat } from '../stores/chat'
import { useAuth } from '../stores/auth'
import ProviderSettings from '../components/ProviderSettings.vue'
import AppearanceSettings from '../components/AppearanceSettings.vue'
import ToolAccessSettings from '../components/ToolAccessSettings.vue'
const chat = useChat(),
  auth = useAuth(),
  router = useRouter()
const currentUsername = ref(''),
  currentPassword = ref(''),
  newUsername = ref(''),
  newPassword = ref(''),
  confirmation = ref(''),
  error = ref(''),
  success = ref(''),
  busy = ref(false)
onMounted(async () => {
  if (!chat.system)
    try {
      await chat.initialize()
    } catch (e) {
      error.value = e instanceof Error ? e.message : '读取设置失败'
    }
})
async function updateCredentials() {
  error.value = ''
  success.value = ''
  const username = newUsername.value.trim() || currentUsername.value.trim()
  const password = newPassword.value || undefined
  if (newPassword.value !== confirmation.value) {
    error.value = '两次新密码不一致。'
    return
  }
  if (username === currentUsername.value.trim() && !password) {
    error.value = '请修改用户名或输入新密码。'
    return
  }
  busy.value = true
  try {
    await auth.updateCredentials(
      currentUsername.value.trim(),
      currentPassword.value,
      username,
      password,
    )
    currentUsername.value = ''
    currentPassword.value = ''
    newUsername.value = ''
    newPassword.value = ''
    confirmation.value = ''
    if (password) {
      chat.clear()
      await router.replace('/login')
    } else {
      success.value = '用户名已更新。'
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '修改失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="settings-page">
    <header class="page-header">
      <div class="header-breadcrumb"><strong>设置与工具</strong></div>
    </header>
    <div class="settings-scroll">
      <div class="settings-content">
        <div class="settings-title">
          <h1>设置</h1>
          <p class="settings-intro">API 供应商、外观、运行环境、工具权限和账户。</p>
        </div>
        <div v-if="error" class="error-banner" role="alert">{{ error }}</div>
        <ProviderSettings />
        <AppearanceSettings />
        <section class="settings-section">
          <div class="section-heading">
            <span class="section-index">03</span>
            <div>
              <h2>运行环境</h2>
              <p>当前连接的后端与工作目录</p>
            </div>
          </div>
          <dl class="environment-grid">
            <div>
              <dt>操作系统</dt>
              <dd>{{ chat.system?.platform ?? '—' }}</dd>
            </div>
            <div>
              <dt>Python</dt>
              <dd>{{ chat.system?.python ?? '—' }}</dd>
            </div>
            <div>
              <dt>模型</dt>
              <dd>{{ chat.system?.model ?? '—' }}</dd>
            </div>
            <div>
              <dt>通信方式</dt>
              <dd>{{ chat.system?.transport ?? '—' }}</dd>
            </div>
            <div class="wide">
              <dt>工作目录</dt>
              <dd class="mono">{{ chat.system?.workspace ?? '—' }}</dd>
            </div>
          </dl>
        </section>
        <ToolAccessSettings />
        <section class="settings-section">
          <div class="section-heading">
            <span class="section-index">06</span>
            <div>
              <h2>
                可用工具<span class="count-badge">{{ chat.system?.tools.length ?? 0 }}</span>
              </h2>
              <p>对话中按需调用，过程记录在右侧面板</p>
            </div>
          </div>
          <div class="tool-catalog">
            <div v-for="tool in chat.system?.tools" :key="tool.name">
              <code>{{ tool.name }}</code>
              <p>{{ tool.description }}</p>
            </div>
          </div>
          <div class="permission-note">
            <p>
              {{
                chat.system?.elevation_enabled
                  ? '普通工具使用普通权限。提权调用需在独立网页批准。'
                  : '工具以当前后端用户的权限运行，管理员提权尚未启用。'
              }}
            </p>
          </div>
        </section>
        <section class="settings-section">
          <div class="section-heading">
            <span class="section-index">07</span>
            <div>
              <h2>账户安全</h2>
              <p>可以单独修改用户名或密码。修改密码后需要重新登录。</p>
            </div>
          </div>
          <form class="password-form" @submit.prevent="updateCredentials">
            <label for="current-username">当前用户名</label>
            <input
              id="current-username"
              v-model="currentUsername"
              type="text"
              class="text-input"
              autocomplete="username"
              maxlength="32"
              required
            />
            <label for="current-password">当前密码</label>
            <input
              id="current-password"
              v-model="currentPassword"
              type="password"
              class="text-input"
              autocomplete="current-password"
              maxlength="128"
              required
            />
            <label for="new-username">新用户名</label>
            <input
              id="new-username"
              v-model="newUsername"
              type="text"
              class="text-input"
              autocomplete="off"
              minlength="3"
              maxlength="32"
              placeholder="留空则保留当前用户名"
            />
            <label for="new-password">新密码</label>
            <input
              id="new-password"
              v-model="newPassword"
              type="password"
              class="text-input"
              autocomplete="new-password"
              minlength="12"
              maxlength="128"
              placeholder="至少 12 个字符，留空则保留当前密码"
            />
            <label for="confirm-password">确认新密码</label>
            <input
              id="confirm-password"
              v-model="confirmation"
              type="password"
              class="text-input"
              autocomplete="new-password"
              minlength="12"
              maxlength="128"
              :required="!!newPassword"
            />
            <button class="primary-button" :disabled="busy || !!chat.streamingId">
              {{ busy ? '正在更新…' : '保存账户信息' }}
            </button>
            <p v-if="success" class="success-text" role="status">{{ success }}</p>
          </form>
        </section>
      </div>
    </div>
  </div>
</template>
