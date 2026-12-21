import { defineStore } from 'pinia'
import { ref } from 'vue'

import { apiResponse } from '../api/client'
import { useAuth } from './auth'

const THEME_KEY = 'agent-studio.theme'

function savedTheme(): 'light' | 'dark' {
  try {
    return localStorage.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export const useAppearance = defineStore('appearance', () => {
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
  const theme = ref<'light' | 'dark'>(savedTheme())

  function paint() {
    document.documentElement.dataset.theme = theme.value
  }

  function setTheme(next: 'light' | 'dark') {
    theme.value = next
    paint()
    try {
      localStorage.setItem(THEME_KEY, next)
    } catch {
      // The session keeps the chosen theme when storage is unavailable.
    }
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
      await sync('PUT', jpeg)
    } finally {
      image.close()
    }
  }

  function reset() {
    return sync('DELETE')
  }

  return { background, theme, setTheme, toggleTheme, setBackground, reset, load }
})
