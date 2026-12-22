<script setup lang="ts">
import { ref, computed } from 'vue'
import { api } from '../api/client'
import { useAuth } from '../stores/auth'

const auth = useAuth()
const enabled = computed(() => !!auth.user?.totp_enabled)
const modal = ref<HTMLDialogElement>()
const setup = ref<{ secret: string; qr: string; enrollment: string }>()
const password = ref('')
const code = ref('')
const busy = ref(false)
const error = ref('')

function clear() {
  password.value = code.value = error.value = ''
  setup.value = undefined
}
async function submit() {
  const user = auth.user
  if (!user || busy.value) return
  busy.value = true
  error.value = ''
  const action = enabled.value ? 'disable' : setup.value ? 'enable' : 'setup'
  try {
    const body = JSON.stringify({
      password: password.value,
      code: code.value || undefined,
      enrollment: setup.value?.enrollment,
    })
    const options = { method: 'POST', body }
    if (action === 'setup') {
      setup.value = await api('/auth/totp/setup', options, user.csrf_token)
    } else {
      await api('/auth/totp/' + action, options, user.csrf_token)
      user.totp_enabled = action === 'enable'
      modal.value?.close()
    }
  } catch (e) {
    code.value = ''
    error.value = e instanceof Error ? e.message : '操作失败，请重试。'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="totp-row">
    <div>
      <strong>身份验证器（TOTP）</strong>
      <p>{{ enabled ? '已开启，登录时需输入动态验证码。' : '支持 Google 身份验证器等应用。' }}</p>
    </div>
    <button class="secondary-button" type="button" @click="modal?.showModal()">
      {{ enabled ? '关闭' : '开启' }}
    </button>
  </div>
  <dialog
    ref="modal"
    class="app-dialog"
    aria-labelledby="totp-heading"
    @close="clear"
    @cancel="busy && $event.preventDefault()"
  >
    <h2 id="totp-heading">{{ enabled ? '关闭' : '绑定' }}身份验证器</h2>
    <form @submit.prevent="submit">
      <template v-if="setup">
        <p>用身份验证器扫码，或手动输入下方密钥。请在 10 分钟内完成绑定。</p>
        <img :src="setup.qr" alt="身份验证器绑定二维码" />
        <code>{{ setup.secret }}</code>
      </template>
      <label v-else
        >当前账户密码<input
          v-model="password"
          class="text-input"
          type="password"
          required
          autocomplete="current-password"
          maxlength="128"
      /></label>
      <label v-if="enabled || setup"
        >动态验证码<input
          v-model="code"
          class="text-input"
          required
          inputmode="numeric"
          autocomplete="one-time-code"
          maxlength="6"
          pattern="[0-9]{6}"
          placeholder="输入 6 位验证码"
      /></label>
      <p v-if="error" class="error-banner" role="alert">{{ error }}</p>
      <div class="dialog-actions">
        <button type="button" class="secondary-button" :disabled="busy" @click="modal?.close()">
          取消
        </button>
        <button type="submit" class="primary-button" :disabled="busy">
          {{ enabled ? '确认关闭' : setup ? '确认绑定' : '下一步' }}
        </button>
      </div>
    </form>
  </dialog>
</template>
<style scoped>
.totp-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 18px;
  margin-bottom: 18px;
  border-bottom: 1px solid var(--line);
}
.totp-row p {
  font-size: 13px;
  color: var(--muted);
  margin-top: 5px;
}
img {
  width: min(230px, 100%);
  margin: auto;
}
code {
  overflow-wrap: anywhere;
  text-align: center;
  user-select: all;
}
input {
  width: 100%;
  margin-top: 6px;
}
</style>
