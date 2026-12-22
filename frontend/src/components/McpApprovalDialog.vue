<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useToolAccess } from '../stores/toolAccess'
import { useChat } from '../stores/chat'
import type { McpApproval, OperationApproval } from '../types'

const access = useToolAccess()
const modal = ref<HTMLDialogElement>()
const handling = ref<McpApproval | OperationApproval>()
const busy = ref(false)
const error = ref('')
const current = computed(() => handling.value ?? access.snapshot?.pending[0])

watch(
  [modal, current],
  ([dialog, request]) => {
    if (request && dialog && !dialog.open) dialog.showModal()
    if (!request && dialog?.open) dialog.close()
  },
  { flush: 'post' },
)

const chat = useChat()
const conversation = computed(() =>
  chat.conversations.find((c) => c.id === current.value?.conversation_id),
)
const operation = computed(() =>
  current.value && 'operation' in current.value ? current.value.operation : undefined,
)
function dismissError() {
  error.value = ''
  handling.value = undefined
}

async function decide(approve: boolean) {
  const request = current.value
  if (busy.value || !request) return
  if (error.value) {
    dismissError()
    return
  }
  handling.value = request
  busy.value = true
  try {
    await access.change('/approvals/' + request.id, 'POST', { approve })
    handling.value = undefined
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '操作审批失败。'
    void access.refresh().catch(() => {})
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <dialog
    ref="modal"
    class="app-dialog"
    aria-labelledby="mcp-approval-title"
    @cancel.prevent="decide(false)"
  >
    <template v-if="current" :key="current.id">
      <template v-if="operation">
        <h2 id="mcp-approval-title">
          {{ operation.target ? '允许修改文件？' : '允许执行此操作？' }}
        </h2>
        <p>
          {{ conversation?.title || current.conversation_id }} ·
          {{ operation.agent ? '子智能体 ' + operation.agent : '主智能体' }}
        </p>
        <strong>{{ operation.tool }}</strong>
        <p class="operation-path">工作目录　{{ operation.directory }}</p>
        <p v-if="operation.target" class="operation-path">修改目标　{{ operation.target }}</p>
        <div class="operation-args" tabindex="0">
          <template v-for="(value, key) in operation.arguments" :key="key">
            <small>{{ key }}</small>
            <pre>{{ typeof value === 'string' ? value : JSON.stringify(value, null, 2) }}</pre>
          </template>
        </div>
        <p>仅批准本次调用。命令可使用后端进程的系统权限。</p>
      </template>
      <template v-else-if="'transport' in current">
        <h2 id="mcp-approval-title">允许 Agent 连接 MCP？</h2>
        <p>{{ conversation?.title || current.conversation_id }}</p>
        <p>
          {{
            current.transport === 'stdio'
              ? '允许后，后端会启动这个预配置的本地服务。'
              : '允许后，后端会连接这个 HTTP 端点。'
          }}
        </p>
        <code class="mcp-approval-target">{{ current.target }}</code>
        <p>授权后，此账号可以调用该服务的工具，直到你在设置里移除连接。</p>
      </template>
      <div v-if="error" class="error-banner" role="alert">{{ error }}</div>
      <div class="dialog-actions">
        <button v-if="error" class="secondary-button" type="button" @click="dismissError">
          关闭
        </button>
        <template v-else>
          <button
            class="secondary-button"
            type="button"
            autofocus
            :disabled="busy"
            @click="decide(false)"
          >
            拒绝
          </button>
          <button class="primary-button" type="button" :disabled="busy" @click="decide(true)">
            {{ busy ? '正在处理…' : operation ? '允许一次' : '允许连接' }}
          </button>
        </template>
      </div>
    </template>
  </dialog>
</template>

<style scoped>
.operation-path {
  overflow-wrap: anywhere;
}
.operation-args {
  max-height: 40dvh;
  overflow: auto;
  padding: 12px;
  border-radius: var(--r-sm);
  background: var(--paper);
}
.operation-args pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 4px 0 10px;
  font: 12px/1.6 var(--font-mono);
}
</style>
