<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowUp,
  PanelRight,
  X,
  Square,
  LoaderCircle,
  Paperclip,
  FileText,
  CircleHelp,
} from '@lucide/vue'
import { useChat } from '../stores/chat'
import { useAuth } from '../stores/auth'
import WorkspacePicker from '../components/WorkspacePicker.vue'
import ChatMessage from '../components/ChatMessage.vue'
import ToolCard from '../components/ToolCard.vue'
import ToolQuestion from '../components/ToolQuestion.vue'
import ReasoningSelector from '../components/ReasoningSelector.vue'
import AccessPicker from '../components/AccessPicker.vue'
import type { AccessMode, RunOptions } from '../types'

const chat = useChat(),
  auth = useAuth(),
  route = useRoute(),
  router = useRouter()
const id = computed(() => (typeof route.params.id === 'string' ? route.params.id : ''))
const messages = computed(() => chat.messages[id.value] ?? [])
const conversation = computed(() => chat.conversations.find((item) => item.id === id.value))
const traces = computed(() => messages.value.flatMap((message) => message.tool_events))
const questionsAvailable = computed(() =>
  Boolean(chat.system?.tools.some((tool) => tool.name === 'ask_user_question')),
)
const running = computed(() => chat.streamingId === id.value || chat.remoteRunning[id.value])
const options = ref<RunOptions>()
const attachmentsAvailable = ref(false)
const draft = ref(''),
  error = ref(''),
  loading = ref(false),
  inspector = ref(false),
  help = ref(false)
const scrolling = ref<HTMLElement>(),
  composer = ref<HTMLTextAreaElement>(),
  follow = ref(true)
const selectedFiles = ref<File[]>([])
const fileInput = ref<HTMLInputElement>()
const richLayout = ref(false)
const uploading = ref(false)
const supportedFiles =
  '.png,.jpg,.jpeg,.gif,.webp,.pdf,.doc,.docx,.ppt,.pptx,.txt,.md,.log,.csv,.json,.yaml,.yml,.xls,.xlsx'
const showLayoutOption = computed(() =>
  selectedFiles.value.some((file) => /\.(pdf|docx?|pptx?)$/i.test(file.name)),
)
const pendingMode = ref<AccessMode>('workspace')
const savingMode = ref(false)
async function selectMode(mode: AccessMode) {
  if (!id.value) {
    pendingMode.value = mode
    return
  }
  savingMode.value = true
  try {
    await chat.setAccess(id.value, mode)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '权限切换失败'
  } finally {
    savingMode.value = false
  }
}
const pendingWorkspace = ref('')
const workspace = computed(
  () =>
    (id.value ? conversation.value?.workspace : pendingWorkspace.value) ||
    chat.system?.workspace ||
    '',
)
async function selectWorkspace(path: string) {
  if (id.value) await chat.setWorkspace(id.value, path)
  else pendingWorkspace.value = path
}
const canSend = computed(
  () =>
    Boolean(draft.value.trim() || selectedFiles.value.length) &&
    !!options.value &&
    !savingMode.value &&
    (!selectedFiles.value.length || attachmentsAvailable.value) &&
    !running.value &&
    !chat.streamingId &&
    !loading.value &&
    !uploading.value,
)
const suggestions = [
  {
    title: '探索项目',
    subtitle: '找到入口和主要调用关系',
    text: '查看当前项目的目录结构，找出程序入口并说明主要调用流程。',
  },
  {
    title: '审查代码',
    subtitle: '先分析问题，不改动代码',
    text: '检查当前项目的代码和依赖，找出最值得优先修复的问题。先分析，不修改。',
  },
  {
    title: '运行检查',
    subtitle: '执行 uv pip check 并解释结果',
    text: '在当前项目目录运行 uv pip check，并解释检查结果。',
  },
  {
    title: '梳理依赖',
    subtitle: '查看版本和项目用途',
    text: '查看项目的依赖清单和锁文件，说明主要依赖的版本与用途。',
  },
]
watch(
  id,
  async (value) => {
    error.value = ''
    pendingWorkspace.value = ''
    pendingMode.value = 'workspace'
    draft.value = ''
    selectedFiles.value = []
    richLayout.value = false
    follow.value = true
    if (!value) return
    loading.value = true
    try {
      await chat.load(value)
    } catch (e) {
      error.value = e instanceof Error ? e.message : '读取会话失败'
    } finally {
      loading.value = false
    }
  },
  { immediate: true },
)
watch(
  () =>
    messages.value
      .map(
        (message) =>
          `${message.content.length}:${message.reasoning?.length ?? 0}:${message.status}:${message.tool_events.length}`,
      )
      .join(''),
  async () => {
    if (follow.value) {
      await nextTick()
      scrolling.value?.scrollTo({ top: scrolling.value.scrollHeight, behavior: 'instant' })
    }
  },
)
function trackScroll() {
  const el = scrolling.value
  if (el) follow.value = el.scrollHeight - el.scrollTop - el.clientHeight < 90
}
function suggest(text: string) {
  draft.value = text
  composer.value?.focus()
}
function addFiles(files: File[]) {
  if (!attachmentsAvailable.value || uploading.value) return
  error.value = ''
  for (const file of files) {
    if (selectedFiles.value.length >= 4) {
      error.value = '每条消息最多添加 4 个附件。'
      break
    }
    const extension = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()
    if (
      !supportedFiles.split(',').includes(extension) ||
      !file.size ||
      file.size > 12 * 1024 * 1024
    ) {
      error.value = `无法添加 ${file.name}。请选择支持的格式，单个文件最多 12 MiB。`
    } else {
      selectedFiles.value.push(file)
    }
  }
}
function chooseFiles(event: Event) {
  const input = event.target as HTMLInputElement
  addFiles(Array.from(input.files ?? []))
  input.value = ''
}
function pasteFiles(event: ClipboardEvent) {
  const files = Array.from(event.clipboardData?.files ?? [])
  if (files.length && attachmentsAvailable.value && !uploading.value) {
    event.preventDefault()
    addFiles(files)
  }
}
async function submit() {
  const text = draft.value.trim()
  if (!options.value) return
  const config = { ...options.value }
  const files = [...selectedFiles.value]
  const rich = richLayout.value
  if (!canSend.value) return
  error.value = ''
  follow.value = true
  uploading.value = true
  let target = id.value
  try {
    if (!target) {
      const item = await chat.create(pendingWorkspace.value, pendingMode.value)
      if (!item.access_mode) throw new Error('后端尚未支持权限管理，请重启新版后端。')
      target = item.id
      await router.replace(`/chat/${target}`)
    }
    if (!conversation.value?.access_mode)
      throw new Error('无法确认会话权限，请刷新页面并检查后端版本。')
    const attachments = files.length ? await chat.uploadAttachments(target, files, rich) : []
    if (id.value !== target) {
      await chat.discardAttachments(target, attachments)
      return
    }
    draft.value = ''
    selectedFiles.value = []
    uploading.value = false
    await chat.send(target, text, config.reasoning_effort, attachments, config)
  } catch (e) {
    if (id.value === target) {
      if (!draft.value) draft.value = text
      if (!selectedFiles.value.length) selectedFiles.value = files
      richLayout.value = rich
      error.value = e instanceof Error ? e.message : '执行失败'
    }
  } finally {
    uploading.value = false
  }
}
async function stop() {
  try {
    await chat.stop(id.value)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '停止失败'
  }
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    void submit()
  }
}
</script>

<template>
  <div class="chat-page">
    <header class="page-header">
      <div class="header-breadcrumb">
        <strong>{{ conversation?.title ?? '新会话' }}</strong>
      </div>
      <div class="header-actions">
        <button
          class="header-button"
          :class="{ pressed: inspector }"
          :aria-pressed="inspector"
          @click="inspector = !inspector"
        >
          <PanelRight :size="14" />执行记录<small>{{ traces.length }}</small>
        </button>
      </div>
    </header>
    <div class="chat-workspace">
      <section class="chat-column">
        <div ref="scrolling" class="message-scroll" @scroll="trackScroll">
          <div v-if="!messages.length && !loading" class="welcome">
            <div class="workspace-path">
              <span>{{ workspace }}</span>
            </div>
            <h1>从一个任务开始。</h1>
            <div class="suggestion-grid">
              <button
                v-for="(item, index) in suggestions"
                :key="item.title"
                class="suggestion-card"
                @click="suggest(item.text)"
              >
                <span class="suggestion-index">{{ String(index + 1).padStart(2, '0') }}</span>
                <span class="suggestion-title">{{ item.title }}</span>
                <span class="suggestion-note">{{ item.subtitle }}</span>
              </button>
            </div>
          </div>
          <div v-else-if="loading" class="page-loading">
            <LoaderCircle class="spin" :size="15" />正在读取会话
          </div>
          <div v-else class="message-list">
            <ChatMessage
              v-for="message in messages"
              :key="message.id"
              :message="message"
              :conversation-id="id"
              :username="auth.user?.username ?? 'U'"
              @inspect="inspector = true"
            />
          </div>
        </div>
        <div class="composer-area">
          <ToolQuestion :conversation-id="id" :enabled="questionsAvailable" />
          <div v-if="error" class="error-banner" role="alert">
            <span>{{ error }}</span>
            <button class="icon-button" aria-label="关闭错误" @click="error = ''">
              <X :size="14" />
            </button>
          </div>
          <div v-if="chat.remoteRunning[id] && chat.streamingId !== id" class="info-banner">
            <span>此会话有任务正在执行。</span>
            <button @click="stop">停止生成</button>
          </div>
          <div v-if="!options" class="info-banner">
            <span
              >请在发送键旁选择模型，或前往
              <RouterLink to="/settings">设置与工具</RouterLink> 配置供应商。</span
            >
          </div>
          <form class="composer" @submit.prevent="submit">
            <div v-if="selectedFiles.length" class="composer-attachments">
              <div
                v-for="(file, index) in selectedFiles"
                :key="`${file.name}-${index}`"
                class="attachment-chip"
              >
                <FileText :size="13" /><span>{{ file.name }}</span>
                <button
                  type="button"
                  :aria-label="`移除 ${file.name}`"
                  :disabled="uploading"
                  @click="selectedFiles.splice(index, 1)"
                >
                  <X :size="12" />
                </button>
              </div>
              <label v-if="showLayoutOption" class="layout-option">
                <input v-model="richLayout" type="checkbox" :disabled="uploading" />
                解析文档中的图表
              </label>
              <span class="upload-status">发送后由 DeepSeek 处理</span>
            </div>
            <textarea
              ref="composer"
              v-model="draft"
              aria-label="发送给 Agent 的消息"
              placeholder="描述任务，或粘贴日志和截图…"
              rows="3"
              maxlength="8000"
              @keydown="keydown"
              @paste="pasteFiles"
            />
            <div class="composer-bar">
              <div class="composer-left">
                <input
                  ref="fileInput"
                  type="file"
                  multiple
                  hidden
                  :accept="supportedFiles"
                  @change="chooseFiles"
                />
                <button
                  type="button"
                  class="icon-button"
                  aria-label="添加图片或文件"
                  :title="
                    attachmentsAvailable
                      ? '添加图片或文件，也可以直接粘贴截图'
                      : '附件需要服务器配置 DeepSeek Flash'
                  "
                  :disabled="!attachmentsAvailable || uploading"
                  @click="fileInput?.click()"
                >
                  <Paperclip :size="15" />
                </button>
                <WorkspacePicker
                  :key="id"
                  :path="workspace"
                  :disabled="!!running || uploading || loading"
                  :select="selectWorkspace"
                />
                <AccessPicker
                  :key="'access-' + id"
                  :mode="id ? (conversation?.access_mode ?? 'workspace') : pendingMode"
                  :disabled="
                    !!running || uploading || loading || savingMode || (!!id && !conversation)
                  "
                  @select="selectMode"
                />
                <span v-if="uploading" class="upload-status" role="status">正在上传…</span>
              </div>
              <div class="composer-right">
                <ReasoningSelector
                  v-model="options"
                  :conversation="id"
                  @selected="
                    (name, files) => {
                      if (chat.system) chat.system.model = name || '未配置'
                      attachmentsAvailable = files
                    }
                  "
                />
                <button
                  v-if="running"
                  type="button"
                  class="send-button stop-button"
                  aria-label="停止生成"
                  title="停止生成"
                  @click="stop"
                >
                  <Square :size="12" fill="currentColor" />
                </button>
                <button
                  v-else
                  type="submit"
                  class="send-button"
                  aria-label="发送消息"
                  title="发送"
                  :disabled="!canSend"
                >
                  <ArrowUp :size="16" />
                </button>
              </div>
            </div>
          </form>
          <div class="composer-disclaimer">
            <span>Agent 可以读写本机文件并执行命令，请明确任务范围。</span>
            <button class="subtle-button" aria-label="查看使用说明" @click="help = !help">
              <CircleHelp :size="13" />
            </button>
          </div>
          <p v-if="help" class="help-note">
            执行记录在右上角。停止生成会取消 Agent 后续步骤，已经开始的同步工具可能运行到自身超时。
          </p>
        </div>
      </section>
      <aside v-if="inspector" class="inspector">
        <div class="inspector-heading">
          <div>
            <strong>执行记录</strong>
            <span>{{ traces.length }}</span>
          </div>
          <button class="icon-button" aria-label="关闭执行面板" @click="inspector = false">
            <X :size="15" />
          </button>
        </div>
        <div v-if="!traces.length" class="inspector-empty">
          <span>还没有工具调用。</span>
          <span>命令输出、任务状态和网页来源会出现在这里。</span>
        </div>
        <div v-else class="tool-list">
          <ToolCard v-for="tool in traces" :key="tool.id" :tool="tool" />
        </div>
      </aside>
    </div>
  </div>
</template>
