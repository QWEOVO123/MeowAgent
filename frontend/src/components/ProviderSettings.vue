<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Pencil, Plus, RefreshCw, Trash2 } from '@lucide/vue'
import { api } from '../api/client'
import { useAuth } from '../stores/auth'
import { useChat } from '../stores/chat'
import type { Provider } from '../types'
import ProviderDialog from './ProviderDialog.vue'

const auth = useAuth()
const chat = useChat()
const rows = ref<Provider[]>([])
const dialog = ref<InstanceType<typeof ProviderDialog>>()
const removal = ref<HTMLDialogElement>()
const candidate = ref<Provider>()
const busy = ref('loading')
const error = ref('')
const notice = ref('')
const protocols = {
  responses: 'Responses',
  chat: 'Chat Completions',
  anthropic: 'Anthropic Messages',
}

onMounted(async () => {
  try {
    rows.value = await api<Provider[]>('/providers')
  } catch (e) {
    error.value = e instanceof Error ? e.message : '无法加载供应商。'
  } finally {
    busy.value = ''
  }
})
function saved(row: Provider, refreshed = false) {
  const index = rows.value.findIndex((p) => p.id === row.id)
  if (index < 0) rows.value.push(row)
  else rows.value.splice(index, 1, row)
  error.value = ''
  notice.value = row.name + (refreshed ? ' 的模型列表已刷新。' : ' 已保存，可在对话中选择模型。')
  void chat.refreshSystem().catch(() => {})
}
function requestRemoval(row: Provider) {
  candidate.value = row
  removal.value?.showModal()
}
function confirmRemoval() {
  if (!candidate.value || busy.value) return
  removal.value?.close()
  void act(candidate.value, true)
}
async function act(row: Provider, remove = false) {
  busy.value = row.id
  error.value = notice.value = ''
  try {
    if (remove) {
      await api('/providers/' + row.id, { method: 'DELETE' }, auth.user?.csrf_token)
      rows.value = rows.value.filter((p) => p.id !== row.id)
      notice.value = row.name + ' 已删除。'
      void chat.refreshSystem().catch(() => {})
    } else {
      const result = await api<Provider>(
        '/providers/' + row.id + '/refresh',
        { method: 'POST' },
        auth.user?.csrf_token,
      )
      saved(result, true)
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '操作失败，请重试。'
  } finally {
    busy.value = ''
  }
}
</script>
<template>
  <section class="settings-section" id="providers">
    <div class="section-heading">
      <span class="section-index">01</span>
      <div>
        <h2>API 供应商</h2>
      </div>
      <button type="button" class="add-provider" :disabled="!!busy" @click="dialog?.show()">
        <Plus :size="14" />添加供应商
      </button>
    </div>
    <p class="error-banner" role="alert" v-if="error">{{ error }}</p>
    <p class="notice" role="status" v-else-if="notice">{{ notice }}</p>
    <p v-if="busy === 'loading'">正在读取供应商…</p>
    <p v-else-if="!rows.length && !error" class="empty">
      还没有配置供应商。可以选择 OpenAI、Anthropic、DeepSeek 或自定义地址。
    </p>
    <div v-else class="providers">
      <article v-for="p in rows" :key="p.id">
        <div class="identity">
          <strong>{{ p.name }}</strong>
          <p>
            {{ protocols[p.protocol] }} · {{ p.models.length }} 个模型选项
            <span v-if="p.protocol !== 'chat'">
              · 原生按需加载{{ p.native_tool_search ? '已开启' : '已关闭' }}</span
            >
          </p>
          <code v-if="p.base_url">{{ p.base_url }}</code>
          <code v-else>{{ p.models[0]?.model }}</code>
        </div>
        <div class="controls" v-if="p.id !== 'env'">
          <button type="button" :disabled="!!busy" @click="dialog?.show(p)">
            <Pencil :size="13" />编辑
          </button>
          <button type="button" :disabled="!!busy" @click="act(p)">
            <RefreshCw :size="13" />{{ busy === p.id ? '处理中…' : '刷新模型' }}
          </button>
          <button type="button" :disabled="!!busy" class="remove" @click="requestRemoval(p)">
            <Trash2 :size="13" />删除
          </button>
        </div>
        <span v-else class="readonly">只读 · 由服务器环境变量提供</span>
      </article>
    </div>
    <ProviderDialog ref="dialog" @saved="saved" />
    <dialog
      ref="removal"
      class="app-dialog"
      role="alertdialog"
      aria-labelledby="remove-provider"
      @close="candidate = undefined"
    >
      <h2 id="remove-provider">删除供应商？</h2>
      <p>将删除「{{ candidate?.name }}」和已保存的密钥。已有对话记录会保留。</p>
      <div class="dialog-actions">
        <button type="button" class="secondary-button" autofocus @click="removal?.close()">
          取消
        </button>
        <button type="button" class="remove" :disabled="!!busy" @click="confirmRemoval">
          确认删除
        </button>
      </div>
    </dialog>
  </section>
</template>
<style scoped>
.section-heading {
  align-items: center;
  flex-wrap: wrap;
}
button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  border-radius: 7px;
  padding: 7px 9px;
  font-size: 12px;
  color: var(--ink-2);
}
button:hover {
  background: var(--paper-2);
}
.add-provider {
  margin-left: auto;
  border: 1px solid var(--line-strong);
  background: var(--card);
  color: var(--accent-ink);
  font-weight: 600;
}
.providers,
.empty {
  border: 1px solid var(--line);
  background: var(--card);
  border-radius: var(--r-sm);
}
article {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  padding: 14px 16px;
}
article + article {
  border-top: 1px solid var(--line);
}
.identity {
  flex: 1 1 185px;
  min-width: 0;
  overflow-wrap: anywhere;
  font-size: 13px;
}
.identity p,
.readonly,
.empty,
.notice {
  color: var(--muted);
  font-size: 12px;
}
.identity p {
  margin: 4px 0;
}
code {
  font-size: 11px;
  color: var(--ink-2);
}
.controls {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
}
.remove {
  color: var(--bad);
}
.empty {
  padding: 16px;
}
.notice {
  color: var(--ok);
}
</style>
