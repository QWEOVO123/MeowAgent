<script setup lang="ts">
import { nextTick, ref } from 'vue'
import { TriangleAlert, X } from '@lucide/vue'
import { api, ApiError } from '../api/client'
import { useAuth } from '../stores/auth'
import type { Provider } from '../types'

const emit = defineEmits<{ saved: [provider: Provider] }>()
const auth = useAuth()
const presets = [
  { name: 'OpenAI · ChatGPT', protocol: 'responses', base_url: 'https://api.openai.com/v1' },
  { name: 'Anthropic · Claude', protocol: 'anthropic', base_url: 'https://api.anthropic.com' },
  { name: 'DeepSeek', protocol: 'responses', base_url: 'https://api.deepseek.com' },
  { name: '自定义', protocol: 'responses', base_url: '' },
] as const
const confirmSearch = ref<HTMLDialogElement>()
const nativeSearch = ref(false)
function resetConnection() {
  token.value = ''
  nativeSearch.value = false
}
function toggleSearch() {
  if (nativeSearch.value) nativeSearch.value = false
  else if (protocol.value !== 'chat') confirmSearch.value?.showModal()
}
function enableSearch() {
  nativeSearch.value = protocol.value !== 'chat'
  confirmSearch.value?.close()
}
const dialog = ref<HTMLDialogElement>(),
  manualBox = ref<HTMLTextAreaElement>()
const preset = ref(0),
  id = ref<string>(),
  name = ref(''),
  protocol = ref<Provider['protocol']>('responses')
const url = ref(''),
  token = ref(''),
  manual = ref(''),
  fallback = ref(false),
  busy = ref(false),
  error = ref('')
function choose(index: number) {
  const item = presets[index]!
  nativeSearch.value = false
  preset.value = index
  name.value = item.name
  protocol.value = item.protocol
  url.value = item.base_url
  token.value = manual.value = error.value = ''
  fallback.value = false
}
function show(row?: Provider) {
  choose(0)
  id.value = row?.id
  if (row) {
    name.value = row.name
    protocol.value = row.protocol
    nativeSearch.value = row.protocol !== 'chat' && row.native_tool_search
    url.value = row.base_url
    manual.value = row.manual.join('\n')
  }
  dialog.value?.showModal()
}
defineExpose({ show })
function close() {
  dialog.value?.close()
  token.value = ''
}
async function save(manualOnly: boolean) {
  const ids = manual.value
    .split(/[\n,，]+/)
    .map((m) => m.trim())
    .filter(Boolean)
  if (manualOnly && !ids.length) {
    error.value = '请输入至少一个模型 ID。'
    return
  }
  busy.value = true
  error.value = ''
  try {
    const row = await api<Provider>(
      '/providers',
      {
        method: 'POST',
        body: JSON.stringify({
          name: name.value,
          id: id.value,
          protocol: protocol.value,
          base_url: url.value,
          api_key: token.value,
          manual: ids,
          manual_only: manualOnly,
          native_tool_search: protocol.value !== 'chat' && nativeSearch.value,
        }),
      },
      auth.user?.csrf_token,
    )
    emit('saved', row)
    close()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '保存失败'
    if (e instanceof ApiError && e.status === 424) {
      fallback.value = true
      await nextTick()
      manualBox.value?.focus()
    }
  } finally {
    busy.value = false
  }
}
function goBack() {
  fallback.value = false
  error.value = ''
}
</script>

<template>
  <Teleport to="body">
    <dialog
      ref="dialog"
      aria-labelledby="provider-heading"
      @cancel="busy && $event.preventDefault()"
      @close="token = ''"
    >
      <form @submit.prevent="save(fallback)">
        <header>
          <h3 id="provider-heading">
            {{ fallback ? '手动添加模型' : id ? '编辑供应商' : '添加 API 供应商' }}
          </h3>
          <button type="button" :disabled="busy" aria-label="关闭" @click="close">
            <X :size="18" />
          </button>
        </header>
        <fieldset :disabled="busy">
          <template v-if="!fallback">
            <label v-if="!id"
              >供应商预设<select
                :value="preset"
                @change="choose(Number(($event.target as HTMLSelectElement).value))"
              >
                <option v-for="(p, i) in presets" :key="p.name" :value="i">{{ p.name }}</option>
              </select></label
            >
            <label>显示名称<input v-model.trim="name" required maxlength="80" /></label>
            <label
              >API 协议<select v-model="protocol" @change="nativeSearch = false">
                <option value="responses">OpenAI Responses</option>
                <option value="chat">OpenAI Chat Completions</option>
                <option value="anthropic">Anthropic Messages</option>
              </select></label
            >
            <div v-if="protocol === 'chat'" class="warning" role="status">
              <strong><TriangleAlert :size="16" />不推荐使用 Chat Completions</strong>
              此协议每轮加载所有可用工具的定义。建议优先选择 Responses API 或 Anthropic Messages
              API。
            </div>
            <label
              >API 基础地址<input
                type="url"
                v-model.trim="url"
                placeholder="https://example.com/v1"
                required
                @input="resetConnection"
            /></label>
            <label
              >API Key<input
                v-model="token"
                autocomplete="new-password"
                type="password"
                :required="!id"
                :placeholder="id ? '保留原密钥，变更地址或协议时需重新输入' : '输入该供应商的密钥'"
            /></label>
            <div v-if="protocol !== 'chat'" class="search-setting">
              <div>
                <strong id="native-label">原生工具按需加载</strong>
                <small>由供应商搜索并加载非常用工具。默认关闭。</small>
              </div>
              <button
                type="button"
                role="switch"
                aria-labelledby="native-label"
                :aria-checked="nativeSearch"
                class="switch"
                @click="toggleSearch"
              >
                <span />
              </button>
            </div>
            <small>密钥由后端加密保存。选择此供应商后，对话历史会发送至该地址。</small>
          </template>
          <p v-if="error" role="alert">{{ error }}</p>
          <label
            >{{ fallback ? '模型 ID' : '补充模型 ID（可选）'
            }}<textarea ref="manualBox" v-model="manual" rows="3" placeholder="每行一个模型 ID" />
          </label>
          <footer>
            <button v-if="fallback" type="button" @click="goBack">返回</button>
            <button v-if="!fallback && manual.trim()" type="button" @click="save(true)">
              仅手动保存
            </button>
            <button class="primary" type="submit">
              {{ busy ? '处理中…' : fallback ? '确认添加' : id ? '保存修改' : '获取模型并保存' }}
            </button>
          </footer>
        </fieldset>
      </form>
    </dialog>
    <dialog
      ref="confirmSearch"
      role="alertdialog"
      aria-labelledby="search-heading"
      aria-describedby="search-details"
    >
      <header>
        <h3 id="search-heading"><TriangleAlert :size="22" />确认供应商支持原生工具按需加载？</h3>
      </header>
      <div id="search-details">
        <p>
          该设置对「{{ name || '当前供应商' }}」下的所有模型生效。请确认供应商和要使用的模型均支持
          {{
            protocol === 'responses'
              ? 'Responses 服务端 tool_search'
              : 'Anthropic 服务端 BM25 工具搜索'
          }}
          和 defer_loading。
        </p>
        <p>
          仅兼容 API 格式或支持客户端搜索还不够。若不支持，请求可能失败或仍按全量工具计费。MeowAgent
          不会改用客户端搜索。
        </p>
        <p v-if="url.includes('api.deepseek.com')">
          DeepSeek 的客户端工具搜索与此开关不同，建议保持关闭。
        </p>
      </div>
      <footer>
        <button type="button" autofocus @click="confirmSearch?.close()">取消，保持关闭</button>
        <button type="button" class="primary" @click="enableSearch">确认支持并开启</button>
      </footer>
    </dialog>
  </Teleport>
</template>

<style scoped>
dialog {
  margin: auto;
  color: var(--ink);
  background: var(--card);
  width: min(440px, 94vw);
  max-height: 90dvh;
  border: 1px solid var(--line);
  border-radius: 18px;
  padding: 22px;
  box-shadow: var(--shadow);
}
dialog::backdrop {
  background: #12100d66;
}
fieldset {
  border: 0;
  padding: 0;
  min-width: 0;
  margin: 0;
  display: grid;
  gap: 12px;
}
header,
footer {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
}
header {
  margin-bottom: 18px;
}
h3 {
  margin: 0;
  font-size: 17px;
}
label {
  display: grid;
  gap: 5px;
  font-size: 13px;
}
input,
select,
textarea {
  width: 100%;
  min-width: 0;
  border-radius: 8px;
  padding: 9px;
  border: 1px solid var(--line-strong);
  background: var(--paper);
  color: var(--ink);
  font: inherit;
}
small {
  color: var(--muted);
  line-height: 1.6;
}
button {
  font-size: 13px;
}
.primary {
  background: var(--accent);
  color: white;
  border-radius: 9px;
  padding: 10px 14px;
  margin-left: auto;
}
p {
  color: var(--bad);
}
.search-setting,
.warning {
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  font-size: 13px;
  line-height: 1.55;
}
.search-setting {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.search-setting small {
  display: block;
  margin-top: 3px;
}
.switch {
  flex-shrink: 0;
  width: 38px;
  height: 22px;
  border-radius: 20px;
  padding: 3px;
  background: var(--muted);
}
.switch span {
  display: block;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  background: white;
}
.switch[aria-checked='true'] {
  background: var(--accent);
}
.switch[aria-checked='true'] span {
  transform: translateX(16px);
}
.warning {
  background: var(--accent-soft);
  color: var(--accent-ink);
}
.warning strong,
#search-heading {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--accent-ink);
}
#search-details p {
  font-size: 14px;
  line-height: 1.65;
  color: var(--ink);
  margin-bottom: 16px;
  overflow-wrap: anywhere;
}
#search-details p:last-child {
  color: var(--accent-ink);
}
dialog[role='alertdialog']::backdrop {
  background: #100e0a99;
}
</style>
