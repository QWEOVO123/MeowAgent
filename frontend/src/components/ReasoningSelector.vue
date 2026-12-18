<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Check, ChevronDown, Users } from '@lucide/vue'
import { api } from '../api/client'
import { useAuth } from '../stores/auth'
import type { ModelInfo, Provider, ReasoningEffort, RunOptions } from '../types'

const props = defineProps<{ conversation: string }>()
const emit = defineEmits<{ selected: [name: string, files: boolean] }>()
const options = defineModel<RunOptions>()
const auth = useAuth()
const providers = ref<Provider[]>([])
const root = ref<HTMLElement>()
const panel = ref(''),
  query = ref(''),
  error = ref('')
const labels: Record<ReasoningEffort, string> = {
  auto: '自动',
  none: '关闭',
  minimal: '极低',
  low: '低',
  medium: '中',
  high: '高',
  xhigh: '极高',
  max: '最高',
}
const current = computed(() => providers.value.find((p) => p.id === options.value?.provider_id))
const active = computed(() => current.value?.models.find((m) => m.id === options.value?.model_id))
const levels = computed(() => active.value?.levels ?? [])
const filtered = computed(() =>
  providers.value
    .map((p) => ({
      ...p,
      models: p.models.filter((m) =>
        (p.name + ' ' + m.id + ' ' + m.model)
          .toLowerCase()
          .includes(query.value.trim().toLowerCase()),
      ),
    }))
    .filter((p) => p.models.length || !query.value),
)
function key(id = props.conversation) {
  return 'meowagent:' + auth.user?.id + ':' + (id || 'default')
}
function load(id: string): RunOptions | undefined {
  try {
    return JSON.parse(localStorage.getItem(key(id)) || 'null') ?? undefined
  } catch {
    return undefined
  }
}
function persist() {
  const opt = options.value
  if (!opt) return
  try {
    const value = JSON.stringify(opt)
    localStorage.setItem(key(), value)
    localStorage.setItem(key('default'), value)
    localStorage.setItem(key('level:' + opt.provider_id + ':' + opt.model_id), value)
  } catch {
    /* Private browsing can disable storage. */
  }
}
function pick(p: Provider, m: ModelInfo, saved?: RunOptions) {
  const prior = saved ?? load('level:' + p.id + ':' + m.id)
  const main =
    prior && m.levels.includes(prior.reasoning_effort)
      ? prior.reasoning_effort
      : m.levels.includes('high')
        ? 'high'
        : m.levels[0]!
  const child =
    prior && m.levels.includes(prior.child_effort)
      ? prior.child_effort
      : m.levels.includes('medium')
        ? 'medium'
        : m.levels.includes('low')
          ? 'low'
          : main
  options.value = {
    provider_id: p.id,
    model_id: m.id,
    reasoning_effort: main,
    child_effort: m.levels.indexOf(child) > m.levels.indexOf(main) ? main : child,
    multi_agent: prior?.multi_agent ?? false,
    max_calls: prior?.max_calls ?? 100,
    max_children: prior?.max_children ?? 8,
    token_limit: prior?.token_limit ?? null,
  }
  panel.value = query.value = error.value = ''
  emit('selected', m.model, !!m.attachments)
}
function restore() {
  const saved = load(props.conversation) ?? load('default')
  const p = saved ? providers.value.find((x) => x.id === saved.provider_id) : providers.value[0]
  const m = saved ? p?.models.find((x) => x.id === saved.model_id) : p?.models[0]
  if (p && m) pick(p, m, saved)
  else {
    options.value = undefined
    emit('selected', '', false)
  }
}
watch(() => props.conversation, restore)
watch(options, persist, { deep: true })
function change(main: ReasoningEffort) {
  if (!options.value) return
  options.value.reasoning_effort = main
  if (levels.value.indexOf(options.value.child_effort) > levels.value.indexOf(main))
    options.value.child_effort = main
}
function outside(event: Event) {
  if (!root.value?.contains(event.target as Node)) panel.value = ''
}
onMounted(async () => {
  document.addEventListener('pointerdown', outside)
  try {
    providers.value = await api<Provider[]>('/providers')
    restore()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '加载失败'
  }
})
onUnmounted(() => document.removeEventListener('pointerdown', outside))
function toggleModels() {
  panel.value = panel.value === 'models' ? '' : 'models'
  query.value = ''
}
</script>

<template>
  <div class="chooser" ref="root" @keydown.esc.stop="panel = ''" @keydown.enter.stop>
    <button
      type="button"
      class="reasoning-trigger"
      :aria-label="active ? '选择模型 · ' + active.id : '选择模型'"
      :title="active ? current?.name + ' · ' + active.model : '选择模型'"
      :aria-expanded="panel === 'models'"
      @click="toggleModels"
    >
      <strong>{{ active?.id || '选择模型' }}</strong><ChevronDown :size="12" />
    </button>
    <button
      v-if="options"
      type="button"
      class="reasoning-trigger"
      aria-label="思考强度与多智能体"
      :aria-expanded="panel === 'effort'"
      @click="panel = panel === 'effort' ? '' : 'effort'"
    >
      <Users v-if="options.multi_agent" :size="13" />{{ labels[options.reasoning_effort]
      }}<template v-if="options.multi_agent"> / {{ labels[options.child_effort] }}</template
      ><ChevronDown :size="12" />
    </button>
    <section v-if="panel === 'models'" class="picker">
      <input
        v-model="query"
        type="search"
        placeholder="搜索供应商或模型"
        aria-label="搜索模型"
        @keydown.enter.prevent
      />
      <p v-if="error">{{ error }}</p>
      <div class="models">
        <div v-for="p in filtered" :key="p.id">
          <header>
            <b>{{ p.name }}</b>
          </header>
          <button type="button" class="row" v-for="m in p.models" :key="m.id" @click="pick(p, m)">
            <span
              >{{ m.id }}<small v-if="m.id.startsWith('@')">自动解析 · {{ m.model }}</small
              ><small v-else-if="['chat-latest', 'deepseek-flash'].includes(m.id)"
                >滚动别名</small
              ></span
            >
            <Check v-if="options?.provider_id === p.id && options.model_id === m.id" :size="15" />
          </button>
        </div>
        <p v-if="!filtered.length">
          {{ providers.length ? '没有匹配的模型' : '请先前往设置与工具配置供应商。' }}
        </p>
      </div>
    </section>
    <section v-if="panel === 'effort' && options" class="picker">
      <label class="toggle"
        >多智能体模式<input type="checkbox" v-model="options.multi_agent"
      /></label>
      <p>{{ options.multi_agent ? '主智能体' : '思考强度' }}</p>
      <div class="choices">
        <button
          type="button"
          v-for="l in levels"
          :key="l"
          :aria-pressed="options.reasoning_effort === l"
          @click="change(l)"
        >
          {{ labels[l] }}
        </button>
      </div>
      <template v-if="options.multi_agent">
        <p>子智能体</p>
        <div class="choices">
          <button
            type="button"
            v-for="(l, i) in levels"
            :key="l"
            :disabled="i > levels.indexOf(options.reasoning_effort)"
            :aria-pressed="options.child_effort === l"
            @click="options.child_effort = l"
          >
            {{ labels[l] }}
          </button>
        </div>
        <small>全部子智能体使用同一模型，强度不超过主智能体。</small>
      </template>
      <details>
        <summary>本轮共享预算</summary>
        <label
          >模型请求次数<input
            type="number"
            v-model.number="options.max_calls"
            min="1"
            max="1000"
            required
        /></label>
        <label v-if="options.multi_agent"
          >子智能体总数<input
            type="number"
            v-model.number="options.max_children"
            min="1"
            max="64"
            required
        /></label>
        <label
          >Token 阈值<input
            type="number"
            :value="options.token_limit ?? ''"
            @input="options.token_limit = Number(($event.target as HTMLInputElement).value) || null"
            min="1"
            max="100000000"
            placeholder="不限"
        /></label>
        <small>供应商上报用量后检查阈值，达到后停止新请求。已发出的请求可能超出阈值。</small>
      </details>
    </section>
  </div>
</template>

<style scoped>
.chooser {
  display: flex;
  align-items: center;
  position: relative;
  min-width: 0;
}
.reasoning-trigger strong {
  max-width: min(28vw, 190px);
  overflow: hidden;
  text-overflow: ellipsis;
}
.picker {
  position: absolute;
  right: 0;
  bottom: calc(100% + 10px);
  z-index: 35;
  background: var(--card);
  color: var(--ink);
  width: min(306px, calc(100vw - 80px));
  border: 1px solid var(--line-strong);
  border-radius: 14px;
  box-shadow: var(--shadow);
  padding: 13px;
  font-size: 13px;
  max-height: 62dvh;
  overflow: auto;
}
.picker input:not([type='checkbox']) {
  border: 1px solid var(--line);
  border-radius: 7px;
  padding: 7px;
  background: var(--paper);
  color: var(--ink);
  font-size: 12px;
  width: 100%;
}
.picker input[type='number'] {
  max-width: 103px;
}
input[type='checkbox'] {
  accent-color: var(--accent);
  width: 17px;
  height: 17px;
}
.models {
  max-height: 37dvh;
  overflow: auto;
  margin: 8px 0;
}
.row,
header,
label,
.choices {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.row,
header {
  padding: 7px;
  width: 100%;
  text-align: left;
  overflow-wrap: anywhere;
}
header {
  color: var(--muted);
  font-size: 12px;
}
.row:hover,
.choices button:hover {
  background: var(--paper-2);
  border-radius: 7px;
}
.row svg {
  color: var(--accent);
  flex-shrink: 0;
}
.toggle {
  font-weight: 600;
  border-bottom: 1px solid var(--line);
  padding-bottom: 10px;
}
.choices {
  flex-wrap: wrap;
  gap: 4px;
}
.choices button {
  flex: 1;
  padding: 7px 4px;
  border-radius: 7px;
  background: var(--paper-2);
  white-space: nowrap;
  font-size: 12px;
}
.choices button[aria-pressed='true'] {
  color: var(--accent-ink);
  background: var(--accent-soft);
  font-weight: 600;
}
.choices button:disabled {
  opacity: 0.35;
  cursor: not-allowed;
}
small,
p {
  display: block;
  color: var(--muted);
  margin: 8px 0 4px;
  line-height: 1.55;
  font-size: 12px;
}
details {
  margin-top: 14px;
  border-top: 1px solid var(--line);
  padding-top: 10px;
}
summary {
  cursor: pointer;
}
details label {
  margin-top: 8px;
}
</style>
