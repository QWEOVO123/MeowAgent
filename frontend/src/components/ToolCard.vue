<script setup lang="ts">
import { computed, ref, nextTick } from 'vue'
import { Check, ChevronRight, ExternalLink, Globe, LoaderCircle, Terminal, X } from '@lucide/vue'
import type { ToolTrace } from '../types'
const props = defineProps<{ tool: ToolTrace }>()
function record(value: unknown): Record<string, unknown> | undefined {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined
}
function publicLink(value: unknown) {
  if (typeof value !== 'string') return undefined
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password
      ? url.href
      : undefined
  } catch {
    return undefined
  }
}
const output = computed(() => record(props.tool.output))
const downloads = computed(() => {
  const files = output.value?.files
  if (props.tool.name !== 'present' || !Array.isArray(files)) return []
  return files.flatMap((item) => {
    const file = record(item)
    const href = file?.download_url
    return typeof href === 'string' &&
      /^\/api\/conversations\/[0-9a-f-]{36}\/deliverables\/[0-9a-f]{32}$/.test(href)
      ? [{ href, name: typeof file?.name === 'string' ? file.name : '交付文件' }]
      : []
  })
})
const web = computed(() => props.tool.name === 'web_search' || props.tool.name === 'web_fetch')
const sources = computed(() => {
  const rows = output.value?.results
  return (Array.isArray(rows) ? rows : [output.value]).flatMap((value) => {
    const row = record(value)
    const href = publicLink(row?.url)
    return href
      ? [
          {
            href,
            title: String(row?.title || href),
            summary: typeof row?.summary === 'string' ? row.summary : '',
            site: typeof row?.site === 'string' ? row.site : new URL(href).hostname,
          },
        ]
      : []
  })
})
const terminal = computed(() => {
  const data = output.value
  if (!data || !('stdout' in data || 'stderr' in data)) return undefined
  const text = (value: unknown) => {
    if (typeof value === 'string') return value
    const page = record(value)
    if (typeof page?.text !== 'string') return undefined
    return page.text + (!page.has_more && typeof page.partial === 'string' ? page.partial : '')
  }
  return {
    stdout: text(data.stdout),
    stderr: text(data.stderr),
    exit: data.exit_code,
    status: data.status,
    truncated:
      data.truncated ||
      data.output_incomplete ||
      record(data.stdout)?.has_more ||
      record(data.stderr)?.has_more ||
      record(data.stdout)?.dropped_chars ||
      record(data.stderr)?.dropped_chars,
  }
})
function format(value: unknown) {
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}
const dialog = ref<HTMLDialogElement>()
const expanded = ref(false)
const labels = { running: '运行中', completed: '已完成', failed: '失败', interrupted: '已中断' }
const status = computed(() => labels[props.tool.status])
const summary = computed(() => {
  const args = record(props.tool.input)
  return [args?.command, args?.path, args?.query, args?.url, args?.pattern, args?.tool_name].find(
    (value): value is string => typeof value === 'string' && value.length > 0,
  )
})
const duration = computed(() => {
  const t = props.tool
  const ms =
    t.duration_ms ??
    (t.started_at && t.finished_at
      ? Math.max(0, Math.round((t.finished_at - t.started_at) * 1000))
      : null)
  if (ms == null) return ''
  return ms < 1000 ? ms + ' ms' : (ms / 1000).toFixed(2) + ' s'
})
function timestamp(time: number, full = false) {
  const date = new Date(time * 1000)
  return (
    (full ? date.toLocaleDateString() + ' ' : '') +
    date.toLocaleTimeString('zh-CN', { hour12: false })
  )
}
async function showDetails() {
  expanded.value = true
  await nextTick()
  dialog.value?.showModal()
}
</script>

<template>
  <button class="tool-card" type="button" aria-haspopup="dialog" @click="showDetails">
    <span class="tool-icon"><Globe v-if="web" :size="16" /><Terminal v-else :size="16" /></span>
    <span class="trace-summary">
      <strong>{{ tool.name }}</strong>
      <span v-if="summary" class="trace-preview">{{ summary }}</span>
      <span class="trace-line">
        <span :class="['trace-status', tool.status]">
          <LoaderCircle v-if="tool.status === 'running'" class="spin" :size="11" />
          <Check v-else-if="tool.status === 'completed'" :size="12" />
          <X v-else :size="12" />{{ status }}
        </span>
        <span v-if="tool.started_at">{{ timestamp(tool.started_at) }}</span>
        <span v-if="duration">{{ duration }}</span>
      </span>
    </span>
    <ChevronRight :size="15" />
  </button>
  <dialog
    v-if="expanded"
    ref="dialog"
    class="trace-dialog"
    :aria-label="'执行详情 · ' + tool.name"
    @close="expanded = false"
    @click.self="dialog?.close()"
  >
    <header>
      <div>
        <div class="trace-line">
          执行详情 <span v-if="tool.sequence">本轮第 {{ tool.sequence }} 次调用</span>
        </div>
        <h2>{{ tool.name }}</h2>
      </div>
      <button
        type="button"
        autofocus
        class="icon-button"
        aria-label="关闭执行详情"
        @click="dialog?.close()"
      >
        <X :size="17" />
      </button>
    </header>
    <div class="tool-detail">
      <dl class="trace-facts">
        <div>
          <dt>状态</dt>
          <dd :class="['trace-status', tool.status]" role="status">{{ status }}</dd>
        </div>
        <div>
          <dt>耗时</dt>
          <dd>{{ duration || '—' }}</dd>
        </div>
        <div>
          <dt>开始时间</dt>
          <dd>{{ tool.started_at ? timestamp(tool.started_at, true) : '—' }}</dd>
        </div>
        <div>
          <dt>结束时间</dt>
          <dd>{{ tool.finished_at ? timestamp(tool.finished_at, true) : '—' }}</dd>
        </div>
      </dl>
      <dl v-if="tool.workspace || output?.workdir || output?.shell" class="trace-paths">
        <template v-if="tool.workspace"
          ><dt>会话工作区</dt>
          <dd>{{ tool.workspace }}</dd></template
        >
        <template v-if="output?.workdir"
          ><dt>执行目录</dt>
          <dd>{{ output.workdir }}</dd></template
        >
        <template v-if="output?.shell"
          ><dt>Shell</dt>
          <dd>{{ output.shell }}</dd></template
        >
      </dl>
      <span class="field-label">调用参数</span>
      <pre>{{ format(tool.input) ?? '无参数' }}</pre>
      <p v-if="tool.status === 'running'" class="trace-line">正在执行，结果会自动更新。</p>
      <p v-else-if="tool.status === 'interrupted'" class="trace-line">
        调用已中断，未收到最终结果。
      </p>
      <p v-if="output?.timed_out" class="danger-text">执行超时</p>
      <pre v-if="terminal && output?.error" class="danger-text">{{ format(output.error) }}</pre>
      <div v-if="downloads.length" class="source-list">
        <a v-for="file in downloads" :key="file.href" :href="file.href" download>{{ file.name }}</a>
      </div>
      <div v-else-if="web && sources.length" class="source-list">
        <a
          v-for="(source, index) in sources"
          :key="`${source.href}-${index}`"
          :href="source.href"
          target="_blank"
          rel="noopener noreferrer"
        >
          <strong>{{ source.title }} <ExternalLink :size="11" /></strong>
          <span>{{ source.site }}</span>
          <p v-if="source.summary">{{ source.summary }}</p>
        </a>
        <details v-if="tool.name === 'web_fetch' && output?.content" class="raw-output">
          <summary>网页正文</summary>
          <pre>{{ output.content }}</pre>
        </details>
      </div>
      <div v-else-if="terminal" class="terminal-output">
        <span class="field-label">{{
          terminal.exit == null ? terminal.status || status : `退出码 ${terminal.exit}`
        }}</span>
        <template v-if="terminal.stdout">
          <span class="field-label">stdout</span>
          <pre>{{ terminal.stdout }}</pre>
        </template>
        <template v-if="terminal.stderr">
          <span class="field-label">stderr</span>
          <pre>{{ terminal.stderr }}</pre>
        </template>
        <p v-if="terminal.truncated" class="field-label">仅显示部分输出</p>
      </div>
      <template v-else-if="tool.output !== undefined">
        <span class="field-label">{{ tool.status === 'failed' ? '错误详情' : '执行结果' }}</span>
        <pre>{{ format(tool.output) }}</pre>
      </template>

      <details
        v-if="
          (terminal || downloads.length || (web && sources.length)) && tool.output !== undefined
        "
        class="raw-output"
      >
        <summary>查看返回数据</summary>
        <pre>{{ format(tool.output) }}</pre>
      </details>
      <dl class="trace-paths trace-ids">
        <dt>调用 ID</dt>
        <dd>{{ tool.id }}</dd>
        <template v-if="tool.run_id"
          ><dt>运行 ID</dt>
          <dd>{{ tool.run_id }}</dd></template
        >
      </dl>
    </div>
  </dialog>
</template>
