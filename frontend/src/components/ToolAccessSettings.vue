<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useToolAccess } from '../stores/toolAccess'

import { useChat } from '../stores/chat'
const chat = useChat()
const access = useToolAccess()
const toolError = ref('')
const query = ref('')
const tools = computed(() => access.snapshot?.tools ?? [])
const disabled = computed(() => new Set(access.snapshot?.disabled_tools))
const enabledCount = computed(() => tools.value.filter((t) => !disabled.value.has(t.name)).length)
const filtered = computed(() => {
  const match = query.value.trim().toLowerCase()
  return tools.value.filter((t) => (t.name + ' ' + t.description).toLowerCase().includes(match))
})
const url = ref('')
const configured = ref('')
const busy = ref(false)
const error = ref('')

function showError(cause: unknown) {
  error.value = cause instanceof Error ? cause.message : '无法更新工具设置。'
}

onMounted(() => access.refresh().catch(showError))

async function change(path: string, method: string, body?: object) {
  busy.value = true
  error.value = ''
  toolError.value = ''
  try {
    await access.change(path, method, body)
    return true
  } catch (cause) {
    if (path.startsWith('/tools/'))
      toolError.value = cause instanceof Error ? cause.message : '更新失败'
    else showError(cause)
    return false
  } finally {
    busy.value = false
  }
}

async function connectUrl() {
  if (await change('/connections', 'POST', { url: url.value.trim() })) url.value = ''
}

async function connectConfigured() {
  if (await change('/connections', 'POST', { configured_server: configured.value }))
    configured.value = ''
}
</script>

<template>
  <section class="settings-section tool-access-settings">
    <div class="section-heading">
      <span class="section-index">04</span>
      <div>
        <h2>MCP 连接</h2>
        <p>手动连接服务，或由 Agent 在对话中发起连接申请</p>
      </div>
    </div>
    <div v-if="error" class="error-banner" role="alert">{{ error }}</div>
    <form class="connection-form" @submit.prevent="connectUrl">
      <label for="mcp-endpoint">Streamable HTTP 端点</label>
      <div>
        <input
          id="mcp-endpoint"
          v-model="url"
          type="url"
          class="text-input"
          placeholder="https://example.com/mcp"
          maxlength="2048"
          autocomplete="off"
          spellcheck="false"
          required
        />
        <button class="secondary-button" :disabled="busy || !url.trim()">连接</button>
      </div>
    </form>
    <form
      v-if="access.snapshot?.configured_servers.length"
      class="connection-form"
      @submit.prevent="connectConfigured"
    >
      <label for="mcp-configured">服务端预配置</label>
      <div>
        <select id="mcp-configured" v-model="configured" class="text-input" required>
          <option value="" disabled>选择服务</option>
          <option
            v-for="server in access.snapshot.configured_servers"
            :key="server"
            :value="server"
          >
            {{ server }}
          </option>
        </select>
        <button class="secondary-button" :disabled="busy || !configured">连接</button>
      </div>
    </form>
    <ul v-if="access.snapshot?.connections.length" class="mcp-connections">
      <li v-for="server in access.snapshot.connections" :key="server.id">
        <div>
          <strong>{{ server.name }}</strong>
          <code>{{ server.target }}</code>
          <small v-if="!server.available">配置已变更，需要重新连接</small>
        </div>
        <button
          type="button"
          role="switch"
          class="access-switch"
          :aria-label="'MCP · ' + server.name"
          :aria-checked="server.enabled"
          :disabled="busy"
          @click="change('/connections/' + server.id, 'PUT', { enabled: !server.enabled })"
        />
        <button
          type="button"
          class="secondary-button"
          :aria-label="'移除 ' + server.name"
          :disabled="busy"
          @click="change('/connections/' + server.id, 'DELETE')"
        >
          移除
        </button>
      </li>
    </ul>
    <p v-else-if="access.snapshot" class="empty-connections">还没有授权的 MCP 服务。</p>
  </section>
  <section class="settings-section">
    <div class="section-heading">
      <span class="section-index">05</span>
      <div>
        <h2>
          可用工具<span class="count-badge">{{ enabledCount }}/{{ tools.length }}</span>
        </h2>
        <p>关闭后，主智能体和子智能体都无法再调用该工具。</p>
      </div>
    </div>
    <input
      v-model="query"
      class="text-input"
      type="search"
      placeholder="搜索工具名称或说明"
      aria-label="搜索工具"
    />
    <p v-if="toolError" class="error-banner" role="alert">{{ toolError }}</p>
    <p v-if="query && !filtered.length">没有匹配的工具</p>
    <div class="tool-catalog">
      <div v-for="tool in filtered" :key="tool.name">
        <code>{{ tool.name }}</code>
        <p>{{ tool.description }}</p>
        <button
          type="button"
          role="switch"
          class="access-switch"
          :aria-label="tool.name"
          :aria-checked="!disabled.has(tool.name)"
          :disabled="busy"
          @click="
            change('/tools/' + encodeURIComponent(tool.name), 'PUT', {
              enabled: disabled.has(tool.name),
            })
          "
        />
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
</template>
