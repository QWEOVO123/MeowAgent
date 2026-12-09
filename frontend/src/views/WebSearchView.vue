<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue'
import { ExternalLink, FileText, Search, X } from '@lucide/vue'
import { api } from '../api/client'
import MarkdownContent from '../components/MarkdownContent.vue'
import { useAuth } from '../stores/auth'

interface SearchHit {
  title: string
  url: string
  summary: string
  site?: string | null
  published_at?: string | null
}

interface PagePreview {
  url: string
  title: string
  content: string
  truncated: boolean
}

const auth = useAuth()
const query = ref('')
const url = ref('')
const searched = ref('')
const results = ref<SearchHit[]>([])
const searchBusy = ref(false)
const searchError = ref('')
const preview = ref<PagePreview>()
const previewBusy = ref(false)
const previewError = ref('')
const previewPanel = ref<HTMLElement>()
let searchRequest: AbortController | undefined
let previewRequest: AbortController | undefined

function externalUrl(value: string): string | undefined {
  try {
    const parsed = new URL(value)
    if (['https:', 'http:'].includes(parsed.protocol) && !parsed.username && !parsed.password) {
      return parsed.href
    }
  } catch {
    // Invalid result URLs have no navigation or preview action.
  }
}

async function search() {
  const term = query.value.trim()
  if (!term) return
  searchRequest?.abort()
  const request = (searchRequest = new AbortController())
  searchBusy.value = true
  searchError.value = ''
  searched.value = ''
  results.value = []
  closePreview()
  try {
    const data = await api<{ results: SearchHit[] }>(
      '/web/search',
      { method: 'POST', body: JSON.stringify({ query: term }), signal: request.signal },
      auth.user?.csrf_token,
    )
    if (!request.signal.aborted) {
      searched.value = term
      results.value = data.results
    }
  } catch (error) {
    if (!request.signal.aborted)
      searchError.value = error instanceof Error ? error.message : '搜索失败。'
  } finally {
    if (searchRequest === request) searchBusy.value = false
  }
}

async function readPage(address: string) {
  const target = address.trim()
  if (!target) return
  previewRequest?.abort()
  const request = (previewRequest = new AbortController())
  preview.value = undefined
  previewError.value = ''
  previewBusy.value = true
  try {
    await nextTick()
    previewPanel.value?.scrollIntoView({ block: 'nearest' })
    const page = await api<PagePreview>(
      '/web/fetch',
      { method: 'POST', body: JSON.stringify({ url: target }), signal: request.signal },
      auth.user?.csrf_token,
    )
    if (!request.signal.aborted) preview.value = page
  } catch (error) {
    if (!request.signal.aborted)
      previewError.value = error instanceof Error ? error.message : '读取失败。'
  } finally {
    if (previewRequest === request) previewBusy.value = false
  }
}

function closePreview() {
  previewRequest?.abort()
  preview.value = undefined
  previewError.value = ''
  previewBusy.value = false
}

onBeforeUnmount(() => {
  searchRequest?.abort()
  previewRequest?.abort()
})
</script>

<template>
  <div class="settings-page">
    <header class="page-header">
      <div class="header-breadcrumb"><strong>网页搜索</strong></div>
    </header>
    <div class="settings-scroll">
      <div class="settings-content lookup">
        <div class="settings-title"><h1>网页搜索</h1></div>
        <div class="lookup-forms">
          <form class="lookup-form" @submit.prevent="search">
            <label for="search-query">搜索词</label>
            <div class="lookup-input">
              <input
                id="search-query"
                v-model="query"
                class="text-input"
                type="search"
                maxlength="128"
                required
              />
              <button class="primary-button" type="submit">
                <Search :size="15" aria-hidden="true" /> 搜索
              </button>
            </div>
          </form>
          <form class="lookup-form" @submit.prevent="readPage(url)">
            <label for="page-url">网页网址</label>
            <div class="lookup-input">
              <input
                id="page-url"
                v-model="url"
                class="text-input"
                type="url"
                placeholder="https://…"
                maxlength="8192"
                required
              />
              <button class="secondary-button" type="submit">
                <FileText :size="15" aria-hidden="true" /> 读取正文
              </button>
            </div>
          </form>
        </div>

        <section
          v-if="preview || previewBusy || previewError"
          ref="previewPanel"
          class="lookup-preview"
          aria-labelledby="lookup-preview-title"
        >
          <div class="lookup-heading">
            <h2 id="lookup-preview-title">{{ preview?.title || '网页正文' }}</h2>
            <button class="icon-button" type="button" aria-label="关闭正文" @click="closePreview">
              <X :size="17" />
            </button>
          </div>
          <p v-if="previewBusy" role="status">正在读取网页…</p>
          <p v-if="previewError" class="error-banner" role="alert">{{ previewError }}</p>
          <template v-if="preview">
            <a
              v-if="externalUrl(preview.url)"
              class="lookup-source"
              :href="externalUrl(preview.url)"
              target="_blank"
              rel="noopener noreferrer"
              >{{ preview.url }} <ExternalLink :size="13"
            /></a>
            <MarkdownContent :content="preview.content" external />
            <p v-if="preview.truncated" class="lookup-meta">正文已截断。打开原网页查看全文。</p>
          </template>
        </section>

        <section
          v-if="searchBusy || searchError || searched"
          aria-labelledby="lookup-results-title"
        >
          <div class="lookup-heading">
            <h2 id="lookup-results-title">搜索结果</h2>
            <span v-if="searched" class="lookup-meta">{{ results.length }} 条</span>
          </div>
          <p v-if="searchBusy" role="status">正在搜索…</p>
          <p v-if="searchError" class="error-banner" role="alert">{{ searchError }}</p>
          <p v-if="searched && !results.length" role="status">没有找到「{{ searched }}」的结果。</p>
          <ol v-if="results.length" class="lookup-results">
            <li v-for="(item, index) in results" :key="index">
              <h3>
                <a
                  v-if="externalUrl(item.url)"
                  :href="externalUrl(item.url)"
                  target="_blank"
                  rel="noopener noreferrer"
                  >{{ item.title || item.url }}</a
                >
                <span v-else>{{ item.title || '无标题' }}</span>
              </h3>
              <p v-if="item.url" class="lookup-meta">
                {{ item.site ? item.site + ' · ' : '' }}{{ item.url }}
              </p>
              <p v-if="item.summary">{{ item.summary }}</p>
              <div class="lookup-actions">
                <button
                  v-if="externalUrl(item.url)"
                  class="secondary-button"
                  type="button"
                  @click="readPage(item.url)"
                >
                  读取正文
                </button>
                <span v-if="item.published_at" class="lookup-meta">{{ item.published_at }}</span>
              </div>
            </li>
          </ol>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.lookup {
  gap: 24px;
}
.lookup-forms,
.lookup-form,
.lookup-preview,
.lookup-results {
  display: grid;
  gap: 12px;
}
.lookup-form {
  gap: 6px;
}
.lookup-form label,
.lookup-meta {
  color: var(--muted);
  font-size: 12px;
}
.lookup-input,
.lookup-heading,
.lookup-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.lookup-input input {
  flex: 1 1 190px;
  min-width: 0;
}
.lookup-input button,
.lookup-source {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.lookup-heading {
  justify-content: space-between;
  margin-bottom: 6px;
}
.lookup-heading h2 {
  font-size: 17px;
}
.lookup-results {
  list-style: none;
  padding: 0;
}
.lookup-results li,
.lookup-preview {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--line);
  background: var(--paper-2);
  overflow-wrap: anywhere;
}
.lookup-results li {
  display: grid;
  gap: 7px;
}
.lookup-results h3 {
  font-size: 16px;
}
.lookup-results a,
.lookup-source {
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
