import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

import { api, apiResponse } from '../api/client'
import type { Appearance } from '../types'
import { useAuth } from './auth'

export const DEFAULT_ACCENT = '#df702e'
const hexColor = /^#[0-9a-f]{6}$/i

export const useAppearance = defineStore('appearance', () => {
  const auth = useAuth()
  const accent = ref(DEFAULT_ACCENT)
  const theme = ref<Appearance['theme']>('light')
  const saveError = ref('')
  const guest: Appearance = {
    theme: document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light',
    accent: DEFAULT_ACCENT,
  }

  function paint(value: Appearance) {
    theme.value = value.theme
    accent.value = value.accent
    document.documentElement.dataset.theme = value.theme
    document.documentElement.style.setProperty('--accent-source', value.accent)
  }

  let saving = false
  let pending: Appearance | undefined
  watch(
    () => auth.user?.csrf_token,
    () => {
      pending = undefined
      saving = false
      saveError.value = ''
      paint(auth.user?.appearance ?? guest)
    },
    { immediate: true, flush: 'sync' },
  )

  async function save(next: Appearance) {
    const owner = auth.user
    if (!owner || (next.theme === theme.value && next.accent === accent.value)) return
    paint(next)
    saveError.value = ''
    pending = next
    if (saving) return
    saving = true
    // Serialize writes and keep only the latest choice while a request is in flight.
    while (pending) {
      const value = pending
      pending = undefined
      try {
        const saved = await api<Appearance>(
          '/auth/appearance',
          {
            method: 'PUT',
            body: JSON.stringify(value),
            keepalive: true,
          },
          owner.csrf_token,
        )
        if (auth.user?.csrf_token !== owner.csrf_token) return
        auth.user.appearance = saved
      } catch {
        if (auth.user?.csrf_token !== owner.csrf_token) return
        if (!pending) {
          paint(auth.user.appearance ?? guest)
          saveError.value = '外观设置未保存，请稍后重试。'
        }
      }
    }
    saving = false
  }

  function setAccent(value: string) {
    if (hexColor.test(value)) return save({ theme: theme.value, accent: value.toLowerCase() })
  }

  function setTheme(value: Appearance['theme']) {
    return save({ theme: value, accent: accent.value })
  }

  const background = ref('')
  let revision = 0

  function replace(image?: Blob) {
    if (background.value) URL.revokeObjectURL(background.value)
    background.value = image ? URL.createObjectURL(image) : ''
  }

  async function sync(method: 'GET' | 'PUT' | 'DELETE', body?: Blob) {
    const current = ++revision
    const headers = body ? { 'Content-Type': 'image/jpeg' } : undefined
    const response = await apiResponse(
      '/background',
      { method, body, headers },
      useAuth().user?.csrf_token,
    )
    const image = response.status === 204 ? undefined : await response.blob()
    if (current === revision) replace(image)
  }

  function load(userId?: string) {
    revision++
    replace()
    if (userId) void sync('GET').catch(() => console.warn('无法加载账户背景图'))
  }
  function toggleTheme() {
    setTheme(theme.value === 'dark' ? 'light' : 'dark')
  }

  async function setBackground(file: File) {
    if (
      !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) ||
      file.size > 16 * 1024 * 1024
    ) {
      throw new Error('请选择 16 MiB 以内的 JPEG、PNG 或 WebP 图片。')
    }
    const owner = auth.user?.csrf_token
    const image = await createImageBitmap(file)
    try {
      const scale = Math.min(1, 1920 / Math.max(image.width, image.height))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(image.width * scale))
      canvas.height = Math.max(1, Math.round(image.height * scale))
      const context = canvas.getContext('2d')
      if (!context) throw new Error('当前浏览器无法处理背景图片。')
      context.fillStyle = '#f4f1e8'
      context.fillRect(0, 0, canvas.width, canvas.height)
      context.drawImage(image, 0, 0, canvas.width, canvas.height)
      const jpeg = await new Promise<Blob>((resolve, reject) =>
        canvas.toBlob(
          (blob) => (blob ? resolve(blob) : reject(new Error('图片处理失败。'))),
          'image/jpeg',
          0.92,
        ),
      )
      if (owner && auth.user?.csrf_token === owner) await sync('PUT', jpeg)
    } finally {
      image.close()
    }
  }

  function reset() {
    return sync('DELETE')
  }

  return {
    saveError,
    background,
    accent,
    setAccent,
    theme,
    setTheme,
    toggleTheme,
    setBackground,
    reset,
    load,
  }
})
