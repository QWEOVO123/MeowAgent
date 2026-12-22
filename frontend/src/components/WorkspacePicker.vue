<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUp, Folder, FolderOpen, HardDrive, X } from '@lucide/vue'
import { api } from '../api/client'
import { useChat } from '../stores/chat'

interface Listing {
  path: string | null
  parent: string | null
  directories: string[]
}
const props = defineProps<{
  path: string
  disabled: boolean
  select: (path: string) => Promise<void>
}>()
const chat = useChat()
const dialog = ref<HTMLDialogElement>()
const listing = ref<Listing>()
const input = ref('')
const busy = ref(false)
const error = ref('')
const label = computed(
  () => props.path.split(/[\\/]/).filter(Boolean).pop() || props.path || '工作区',
)
const list = ref<HTMLElement>()

async function browse(path: string | null) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const data = await api<Listing>(
      '/workspaces' + (path ? '?path=' + encodeURIComponent(path) : ''),
    )
    listing.value = data
    input.value = data.path ?? ''
    list.value?.scrollTo(0, 0)
  } catch (e) {
    error.value = e instanceof Error ? e.message : '无法读取目录'
  } finally {
    busy.value = false
  }
}
function open() {
  listing.value = undefined
  input.value = props.path
  dialog.value?.showModal()
  browse(props.path)
}
function enter(name: string) {
  const parent = listing.value?.path
  browse(parent ? parent.replace(/[\\/]$/, '') + '/' + name : name)
}
async function choose() {
  if (!listing.value?.path || busy.value || props.disabled || input.value !== listing.value.path)
    return
  busy.value = true
  try {
    await props.select(listing.value.path)
    dialog.value?.close()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '切换工作区失败'
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <button
    type="button"
    class="picker"
    :title="path"
    :aria-label="'选择工作区 · ' + path"
    :disabled="disabled || busy"
    @click="open"
  >
    <FolderOpen :size="15" /><span>{{ label }}</span>
  </button>
  <Teleport to="body">
    <dialog ref="dialog" aria-labelledby="workspace-heading">
      <header>
        <h2 id="workspace-heading">选择工作区</h2>
        <button class="icon-button" aria-label="关闭" @click="dialog?.close()">
          <X :size="16" />
        </button>
      </header>
      <nav>
        <button :disabled="busy" @click="browse(null)"><HardDrive :size="14" />此电脑</button>
        <button :disabled="busy" @click="browse(chat.system?.workspace ?? null)">默认目录</button>
        <button :disabled="busy || !listing?.path" @click="browse(listing?.parent ?? null)">
          <ArrowUp :size="14" />上一级
        </button>
      </nav>
      <form @submit.prevent="browse(input)">
        <input
          v-model="input"
          autofocus
          class="text-input"
          aria-label="后端目录路径"
          placeholder="输入后端电脑上的目录路径"
          :disabled="busy"
        />
        <button class="secondary-button" :disabled="busy">前往</button>
      </form>
      <p v-if="error" role="alert" class="error-banner">{{ error }}</p>
      <div class="entries" ref="list" :aria-busy="busy">
        <p v-if="busy">加载中…</p>
        <template v-else-if="listing">
          <button v-for="name in listing.directories" :key="name" @click="enter(name)">
            <Folder v-if="listing.path" :size="16" /><HardDrive v-else :size="16" />{{ name }}
          </button>
          <p v-if="!listing.directories.length">没有子目录</p>
        </template>
      </div>
      <footer>
        <button class="secondary-button" @click="dialog?.close()">取消</button>
        <button
          class="primary-button"
          :disabled="disabled || busy || !listing?.path || input !== listing.path"
          @click="choose"
        >
          选择此目录
        </button>
      </footer>
    </dialog>
  </Teleport>
</template>
<style scoped>
.picker,
header,
form,
nav,
footer,
nav button,
.entries button {
  display: flex;
  align-items: center;
  gap: 8px;
}
.picker {
  color: var(--muted);
  padding: 5px;
  min-width: 26px;
  max-width: 22ch;
  font: 11px var(--font-mono);
}
.picker span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
svg {
  flex-shrink: 0;
}
.picker:hover,
nav button:hover {
  color: var(--accent);
}
dialog {
  margin: auto;
  width: min(510px, 94vw);
  max-height: 92dvh;
  padding: 20px;
  background: var(--paper);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: var(--r-panel);
  box-shadow: var(--shadow);
}
dialog::backdrop {
  background: rgba(20, 18, 15, 0.4);
}
header {
  justify-content: space-between;
}
h2 {
  font-size: 17px;
}
nav {
  margin: 14px 0;
  gap: 16px;
  font-size: 12px;
  flex-wrap: wrap;
}
nav button:last-child {
  margin-left: auto;
}
form input {
  min-width: 0;
  flex: 1;
  font: 12px var(--font-mono);
}
.entries {
  margin: 14px 0;
  height: min(34dvh, 300px);
  overflow: auto;
  border-block: 1px solid var(--line);
}
.entries button {
  width: 100%;
  text-align: left;
  overflow-wrap: anywhere;
  padding: 9px;
  font-size: 13px;
}
.entries button:hover {
  background: var(--paper-2);
}
.entries svg,
.entries p {
  color: var(--muted);
}
.entries p {
  padding: 20px;
  text-align: center;
  font-size: 12px;
}
footer {
  justify-content: flex-end;
}
@media (max-width: 600px) {
  .picker span {
    display: none;
  }
}
</style>
